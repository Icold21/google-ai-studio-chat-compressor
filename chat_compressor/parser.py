"""Parse a chat JSON in the Google AI Studio format.

This is the input format of the tool: a file downloaded from Google AI Studio
or any conversation converted to the same object (see ``template.json``).

The file that Google AI Studio stores on Google Drive looks like this::

    {
      "runSettings": {...},
      "systemInstruction": {...},
      "chunkedPrompt": {"chunks": [ {...}, {...} ]}
    }

Every chunk is either a user message, a model response, or a reasoning block
(``isThought: true``). Attachments come as separate chunks sharing the same
``createTime``, so they are merged into the neighbouring message.

The canonical text of a chunk is its ``text`` field; ``parts`` is only used as
a fallback. This keeps the archive byte-for-byte faithful to the source.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .i18n import DATE_LONG, DATE_SHORT, get_language, t
from .models import (
    Attachment,
    ChatArchive,
    TokenStats,
    Turn,
)

TITLE_MAX_LENGTH = 120


class ChatParseError(ValueError):
    """The chat file could not be parsed."""


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------

_DATE_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%d.%m.%Y %H:%M:%S",
    "%Y/%m/%d %H:%M:%S",
)


def parse_timestamp(value: Any, *, to_local: bool = True) -> datetime | None:
    """Normalise any AI Studio timestamp to a ``datetime``.

    The JSON stores UTC (the ``Z`` suffix). By default the value is converted to
    the local time zone, which is what the user sees in the AI Studio UI.
    """
    if value is None or value == "":
        return None

    if isinstance(value, (int, float)):
        seconds = float(value)
        if seconds > 1e11:  # milliseconds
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
        # Numeric string holding a Unix timestamp.
        try:
            return parse_timestamp(float(raw), to_local=to_local)
        except ValueError:
            return None

    if parsed.tzinfo is not None:
        # Keep everything naive so timestamps from different chunks compare.
        if to_local:
            parsed = parsed.astimezone().replace(tzinfo=None)
        else:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def format_datetime(value: datetime | None, *, style: str = "long") -> str:
    """Format a date for the header (``long``) or the body (``short``)."""
    if value is None:
        return "—"
    template = DATE_SHORT if style == "short" else DATE_LONG
    return value.strftime(template.get(get_language(), DATE_LONG["en"]))


# ---------------------------------------------------------------------------
# Roles and attachments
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
    """Return ``user`` or ``model`` for a chunk."""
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
    """Return ``(thinking, answer)`` extracted from ``parts``."""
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
    """Split a chunk into ``(thinking, answer)`` without losing text."""
    raw_text = chunk.get("text")
    text = raw_text if isinstance(raw_text, str) else ""
    is_thought = bool(chunk.get("isThought"))

    parts = chunk.get("parts")
    part_think, part_answer = ("", "")
    if isinstance(parts, list) and parts:
        part_think, part_answer = _join_parts(parts)

    # Mixed chunk: ``parts`` contains both reasoning and the answer.
    if part_think and part_answer and not is_thought:
        return part_think, part_answer

    if is_thought:
        return (text or part_think).strip(), ""

    return "", (text or part_answer).strip()


# ---------------------------------------------------------------------------
# Intermediate message model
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
    """Merge consecutive chunks of the same author with the same timestamp.

    AI Studio splits one message into several chunks: text, images and documents
    are separate chunks but share ``createTime``. Without merging, the archive
    would contain empty "attachment-only" turns.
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
# Public API
# ---------------------------------------------------------------------------


def _load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8", errors="strict") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise ChatParseError(t("File not found: {path}", path=path)) from exc
    except json.JSONDecodeError as exc:
        raise ChatParseError(
            t(
                "This does not look like a Google AI Studio chat JSON: {message} (line {line})",
                message=exc.msg,
                line=exc.lineno,
            )
        ) from exc
    except UnicodeDecodeError as exc:
        raise ChatParseError(t("The file is not UTF-8 encoded.")) from exc
    except OSError as exc:
        raise ChatParseError(t("Could not read the file: {error}", error=exc)) from exc


def _extract_chunks(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        raise ChatParseError(t("Unknown chat file structure."))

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
        t("The file has no message list (expected chunkedPrompt.chunks).")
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
    for suffix in (" archive", " archieve"):
        if title.lower().endswith(suffix):
            title = title[: -len(suffix)].strip()
    return title[:TITLE_MAX_LENGTH] or t("Conversation archive")


def parse_chat(
    data: Any,
    *,
    source_path: str | Path | None = None,
    to_local: bool = True,
) -> ChatArchive:
    """Turn parsed JSON into a :class:`ChatArchive`."""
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

    # Drop completely empty tails, but keep attachments and errors.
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
        title=_clean_title(path.stem) if path else t("Conversation archive"),
        system_instruction=_extract_text(root.get("systemInstruction")),
        generation=_extract_generation(root),
        start_time=start_time,
        end_time=end_time,
        source_path=path,
        source_size=path.stat().st_size if path and path.exists() else 0,
        stats=stats,
    )


def load_chat(path: str | Path, *, to_local: bool = True) -> ChatArchive:
    """Read and parse a chat JSON file."""
    source = Path(path)
    data = _load_json(source)
    return parse_chat(data, source_path=source, to_local=to_local)
