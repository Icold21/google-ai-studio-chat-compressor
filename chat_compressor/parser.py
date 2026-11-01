"""Разбор JSON-файла чата Google AI Studio.

Файл, который Google AI Studio кладёт на Google Диск, устроен так::

    {
      "runSettings": {...},
      "systemInstruction": {...},
      "chunkedPrompt": {"chunks": [ {...}, {...} ]}
    }

Каждый чанк — это либо сообщение пользователя, либо ответ модели, либо её
«ход мысли» (``isThought: true``). Вложения лежат отдельными чанками с теми же
``createTime``, поэтому при разборе они склеиваются с соседним сообщением.

Парсер ничего не выдумывает: текстом считается поле ``text`` (это канонический
текст чанка), а ``parts`` используется только как резервный источник.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import (
    Attachment,
    ChatArchive,
    TokenStats,
    Turn,
)

TITLE_MAX_LENGTH = 120


class ChatParseError(ValueError):
    """Не удалось разобрать файл чата."""


# ---------------------------------------------------------------------------
# Даты
# ---------------------------------------------------------------------------

_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%d.%m.%Y %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
)


def parse_timestamp(value: Any, *, to_local: bool = True) -> datetime | None:
    """Приводит любую метку времени AI Studio к ``datetime``.

    В JSON время хранится в UTC (суффикс ``Z``). По умолчанию переводим его в
    локальный часовой пояс — так архив показывает привычное пользователю время.
    """
    if value is None or value == "":
        return None

    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds > 1e11:  # миллисекунды
            seconds /= 1000.0
        try:
            return datetime.fromtimestamp(seconds)
        except (OverflowError, OSError, ValueError):
            return None

    if not isinstance(value, str):
        return None

    raw = value.strip()
    if not raw:
        return None

    iso = raw.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError:
        parsed = None

    if parsed is None:
        for fmt in _DATE_FORMATS:
            try:
                parsed = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue

    if parsed is None:
        # Числовая строка с таймстампом.
        try:
            return parse_timestamp(float(raw), to_local=to_local)
        except ValueError:
            return None

    if parsed.tzinfo is not None:
        # Приводим всё к «наивному» локальному (или UTC) времени: так метки
        # из разных чанков корректно сравниваются между собой.
        if to_local:
            parsed = parsed.astimezone().replace(tzinfo=None)
        else:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def format_datetime(value: datetime | None, *, style: str = "long") -> str:
    """Форматирует дату для шапки (``long``) или тела архива (``short``)."""
    if value is None:
        return "—"
    if style == "short":
        return value.strftime("%d.%m.%Y, %H:%M:%S")
    return value.strftime("%d.%m.%Y в %H:%M:%S")


# ---------------------------------------------------------------------------
# Роли и вложения
# ---------------------------------------------------------------------------

_ATTACHMENT_KINDS = {
    "driveimage": "image",
    "drivedocument": "document",
    "driveaudio": "audio",
    "drivevideo": "video",
    "drivefile": "file",
    "inlinedata": "file",
    "filedata": "file",
}


def detect_role(chunk: Any) -> str:
    """Определяет роль чанка: ``user`` или ``model``."""
    if not isinstance(chunk, dict):
        return "user"

    raw = str(
        chunk.get("role")
        or chunk.get("author")
        or chunk.get("chunkType")
        or chunk.get("type")
        or ""
    ).lower()

    if any(token in raw for token in ("model", "assistant", "gemini", "bot")):
        return "model"
    if any(token in raw for token in ("user", "human", "author")):
        return "user"
    if chunk.get("isModel") is True or chunk.get("isThought") is True:
        return "model"
    return "user"


def _extract_attachments(chunk: dict[str, Any]) -> list[Attachment]:
    attachments: list[Attachment] = []
    for key, value in chunk.items():
        kind = _ATTACHMENT_KINDS.get(str(key).lower())
        if kind is None:
            continue
        file_id = None
        if isinstance(value, dict):
            file_id = value.get("id") or value.get("fileId") or value.get("uri")
        elif isinstance(value, str):
            file_id = value
        if kind == "file" and isinstance(value, dict):
            mime = str(value.get("mimeType") or "")
            if mime.startswith("image/"):
                kind = "image"
            elif mime.startswith("video/"):
                kind = "video"
            elif mime.startswith("audio/"):
                kind = "audio"
        attachments.append(
            Attachment(
                kind=kind,
                file_id=str(file_id) if file_id else None,
                token_count=int(chunk.get("tokenCount") or 0),
            )
        )
    return attachments


def _join_parts(parts: Iterable[Any]) -> tuple[str, str]:
    """Возвращает (thinking, answer) из списка ``parts``."""
    thinking: list[str] = []
    answer: list[str] = []
    for part in parts:
        if isinstance(part, str):
            answer.append(part)
            continue
        if not isinstance(part, dict):
            continue
        text = part.get("text") or part.get("content") or ""
        if not text:
            continue
        if part.get("thought") is True:
            thinking.append(text)
        else:
            answer.append(text)
    return "".join(thinking), "".join(answer)


def split_chunk_text(chunk: dict[str, Any]) -> tuple[str, str]:
    """Делит чанк на (thinking, answer), не теряя исходный текст."""
    raw_text = chunk.get("text")
    text = raw_text if isinstance(raw_text, str) else ""
    is_thought = bool(chunk.get("isThought"))

    parts = chunk.get("parts")
    part_think, part_answer = ("", "")
    if isinstance(parts, list) and parts:
        part_think, part_answer = _join_parts(parts)

    # Смешанный чанк: внутри parts есть и мысли, и ответ.
    if part_think and part_answer and not is_thought:
        return part_think, part_answer

    if is_thought:
        return (text or part_think).strip(), ""

    return "", (text or part_answer).strip()


# ---------------------------------------------------------------------------
# Служебные чанки
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _Message:
    role: str
    time: datetime | None
    text: str = ""
    thinking: str = ""
    tokens: int = 0
    thinking_tokens: int = 0
    attachments: list[Attachment] = field(default_factory=list)
    error: str | None = None
    is_thought: bool = False


def _chunk_message(chunk: Any, *, to_local: bool) -> _Message:
    if isinstance(chunk, str):
        return _Message(role="user", time=None, text=chunk.strip())

    if not isinstance(chunk, dict):
        return _Message(role="user", time=None)

    role = detect_role(chunk)
    when = parse_timestamp(chunk.get("createTime"), to_local=to_local)
    thinking, answer = split_chunk_text(chunk)
    tokens = int(chunk.get("tokenCount") or 0)
    error = chunk.get("errorMessage") or chunk.get("error")

    return _Message(
        role=role,
        time=when,
        text=answer,
        thinking=thinking,
        tokens=tokens,
        thinking_tokens=tokens if thinking else 0,
        attachments=_extract_attachments(chunk),
        error=str(error).strip() if error else None,
        is_thought=bool(chunk.get("isThought")),
    )


def _merge_messages(messages: list[_Message]) -> list[_Message]:
    """Склеивает соседние чанки одного автора с одинаковым временем.

    AI Studio разбивает одно сообщение на несколько чанков: текст отдельно,
    изображения и документы — отдельно, но с общим ``createTime``. Без склейки
    в архив попадают пустые «реплики»-вложения.
    """
    merged: list[_Message] = []
    for message in messages:
        if merged:
            last = merged[-1]
            same_author = last.role == message.role
            same_time = last.time is not None and last.time == message.time
            same_state = last.is_thought == message.is_thought
            if same_author and same_time and same_state and not message.error and not last.error:
                last.text = _append_text(last.text, message.text)
                last.thinking = _append_text(last.thinking, message.thinking)
                last.tokens += message.tokens
                last.thinking_tokens += message.thinking_tokens
                last.attachments.extend(message.attachments)
                continue
        merged.append(message)
    return merged


def _append_text(left: str, right: str, separator: str = "\n\n") -> str:
    left, right = left.strip(), right.strip()
    if not left:
        return right
    if not right:
        return left
    return f"{left}{separator}{right}"


# ---------------------------------------------------------------------------
# Публичный API
# ---------------------------------------------------------------------------


def _load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8", errors="strict") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ChatParseError(f"Файл не найден: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ChatParseError(
            f"Файл не похож на JSON чата AI Studio: {exc.msg} (строка {exc.lineno})"
        ) from exc
    except UnicodeDecodeError as exc:
        raise ChatParseError("Файл не в кодировке UTF-8.") from exc
    except OSError as exc:
        raise ChatParseError(f"Не удалось прочитать файл: {exc}") from exc


def _extract_chunks(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        raise ChatParseError("Неизвестная структура файла чата.")

    chunked = data.get("chunkedPrompt")
    if isinstance(chunked, dict):
        chunks = chunked.get("chunks")
        if isinstance(chunks, list):
            return chunks

    for key in ("contents", "prompts", "history", "messages", "chunks"):
        value = data.get(key)
        if isinstance(value, list):
            return value

    raise ChatParseError(
        "В файле нет списка сообщений (ожидался chunkedPrompt.chunks)."
    )


def _extract_text(value: Any) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        parts = value.get("parts")
        if isinstance(parts, list):
            _, answer = _join_parts(parts)
            return answer.strip() or None
        text = value.get("text")
        if isinstance(text, str):
            return text.strip() or None
    return None


def _extract_generation(data: dict[str, Any]) -> dict[str, str]:
    settings = data.get("runSettings") or data.get("generationConfig") or {}
    if not isinstance(settings, dict):
        return {}
    mapping = {
        "temperature": "temperature",
        "topP": "top_p",
        "topK": "top_k",
        "maxOutputTokens": "max_tokens",
        "thinkingLevel": "thinking_level",
    }
    result: dict[str, str] = {}
    for source, target in mapping.items():
        if source in settings and settings[source] is not None:
            result[target] = str(settings[source])
    for flag in ("enableSearchAsATool", "enableCodeExecution", "enableBrowseAsATool"):
        if settings.get(flag):
            result[flag] = "on"
    return result


def _clean_title(stem: str) -> str:
    title = stem.replace("_", " ").strip()
    for suffix in (" archive", " archieve", " аrchive"):
        if title.lower().endswith(suffix):
            title = title[: -len(suffix)].strip()
    return title[:TITLE_MAX_LENGTH] or "Архив общения"


def parse_chat(
    data: Any,
    *,
    source_path: str | Path | None = None,
    to_local: bool = True,
) -> ChatArchive:
    """Превращает распарсенный JSON в :class:`ChatArchive`."""
    path = Path(source_path) if source_path else None
    chunks = _extract_chunks(data)

    messages = _merge_messages([_chunk_message(item, to_local=to_local) for item in chunks])

    turns: list[Turn] = []
    current: Turn | None = None
    stats = TokenStats()

    for message in messages:
        if message.role == "user":
            if current is not None:
                turns.append(current)
            current = Turn(
                user_text=message.text,
                user_time=message.time,
                attachments=list(message.attachments),
                input_tokens=message.tokens,
            )
            stats.input_tokens += message.tokens
            continue

        if current is None:
            current = Turn(user_time=message.time)

        if message.thinking:
            current.model_thinking = _append_text(current.model_thinking, message.thinking)
            current.thinking_tokens += message.thinking_tokens
            stats.thinking_tokens += message.thinking_tokens
        if message.text:
            current.model_text = _append_text(current.model_text, message.text)
            current.output_tokens += message.tokens
            stats.output_tokens += message.tokens
        if message.time:
            current.model_time = message.time
        if message.error:
            current.error = message.error

    if current is not None:
        turns.append(current)

    # Выбрасываем полностью пустые хвосты, но сохраняем вложения и ошибки.
    turns = [turn for turn in turns if not turn.is_empty]

    start_time = next((turn.user_time for turn in turns if turn.user_time), None)
    end_time = next((turn.model_time for turn in reversed(turns) if turn.model_time), None)

    root = data if isinstance(data, dict) else {}
    settings = root.get("runSettings") or root.get("generationConfig") or {}
    model = (
        (settings.get("model") if isinstance(settings, dict) else None)
        or root.get("model")
        or root.get("modelName")
        or "Gemini (Google AI Studio)"
    )

    return ChatArchive(
        turns=turns,
        model=str(model),
        title=_clean_title(path.stem) if path else "Архив общения",
        system_instruction=_extract_text(root.get("systemInstruction")),
        generation=_extract_generation(root),
        start_time=start_time,
        end_time=end_time,
        source_path=path,
        source_size=path.stat().st_size if path and path.exists() else 0,
        stats=stats,
    )


def load_chat(path: str | Path, *, to_local: bool = True) -> ChatArchive:
    """Читает и разбирает JSON-файл чата."""
    source = Path(path)
    data = _load_json(source)
    return parse_chat(data, source_path=source, to_local=to_local)
