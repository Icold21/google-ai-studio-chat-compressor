"""Модели данных утилиты.

Здесь описаны структуры, которыми обмениваются парсер, пайплайн
суммаризации и экспортёры. Никакой логики работы с файлами — только данные.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Вложения
# ---------------------------------------------------------------------------

_ATTACHMENT_TITLES = {
    "image": ("изображение", "изображения", "изображений"),
    "document": ("документ", "документа", "документов"),
    "audio": ("аудиофайл", "аудиофайла", "аудиофайлов"),
    "video": ("видео", "видео", "видео"),
    "file": ("файл", "файла", "файлов"),
}


def plural_ru(count: int, forms: tuple[str, str, str]) -> str:
    """Русская форма слова для числа: 1 изображение, 2 изображения, 5 изображений."""
    count = abs(count)
    if count % 10 == 1 and count % 100 != 11:
        return forms[0]
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return forms[1]
    return forms[2]


@dataclass(slots=True)
class Attachment:
    """Вложение сообщения (изображение, документ и т.п.).

    Содержимое вложений Google AI Studio хранит на Диске — в JSON остаются
    только идентификаторы, поэтому в архив попадает лишь факт вложения.
    """

    kind: str = "file"
    file_id: str | None = None
    token_count: int = 0

    @property
    def label(self) -> str:
        return _ATTACHMENT_TITLES.get(self.kind, _ATTACHMENT_TITLES["file"])[2]


def describe_attachments(attachments: list[Attachment]) -> str:
    """Короткая подпись вида «1 документ, 2 изображения»."""
    if not attachments:
        return ""
    counts: dict[str, int] = {}
    for item in attachments:
        counts[item.kind] = counts.get(item.kind, 0) + 1
    parts = []
    for kind, count in counts.items():
        forms = _ATTACHMENT_TITLES.get(kind, _ATTACHMENT_TITLES["file"])
        parts.append(f"{count} {plural_ru(count, forms)}")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# Реплики и архив
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Turn:
    """Одна диалоговая пара: сообщение пользователя и ответ модели."""

    user_text: str = ""
    user_time: datetime | None = None
    model_text: str = ""
    model_thinking: str = ""
    model_time: datetime | None = None
    attachments: list[Attachment] = field(default_factory=list)
    error: str | None = None

    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0

    @property
    def has_user_content(self) -> bool:
        return bool(self.user_text.strip()) or bool(self.attachments)

    @property
    def attachments_label(self) -> str:
        return describe_attachments(self.attachments)

    @property
    def is_empty(self) -> bool:
        return not self.has_user_content and not self.model_text.strip()


@dataclass(slots=True)
class TokenStats:
    """Статистика токенов — те же цифры, что показывает интерфейс AI Studio."""

    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.thinking_tokens


@dataclass(slots=True)
class ChatArchive:
    """Разобранный чат целиком."""

    turns: list[Turn]
    model: str = "Gemini (Google AI Studio)"
    title: str = "Архив общения"
    system_instruction: str | None = None
    generation: dict[str, str] = field(default_factory=dict)
    start_time: datetime | None = None
    end_time: datetime | None = None
    source_path: Path | None = None
    source_size: int = 0
    stats: TokenStats = field(default_factory=TokenStats)

    @property
    def turn_count(self) -> int:
        return len(self.turns)

    def split_finale(self, count: int) -> tuple[list[Turn], list[Turn]]:
        """Делит реплики на основную часть и финальный блок из ``count`` реплик."""
        if count <= 0:
            return list(self.turns), []
        if count >= len(self.turns):
            return [], list(self.turns)
        return self.turns[:-count], self.turns[-count:]


# ---------------------------------------------------------------------------
# Настройки сборки
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class LayoutOptions:
    """Параметры оформления архива."""

    user_name: str = "Пользователь"
    assistant_name: str = "Ассистент"
    title: str = "Архив общения"
    subtitle: str = ""
    analyst_label: str = ""
    mode: str = "standard"  # "standard" | "extended"

    @property
    def is_extended(self) -> bool:
        return self.mode == "extended"


@dataclass(slots=True)
class OllamaConfig:
    """Параметры локальной модели-аналитика."""

    url: str = "http://localhost:11434"
    model: str = "qwen3.5:4b"
    num_ctx: int = 8192
    temperature: float = 0.2
    top_p: float = 0.95
    num_predict: int = 600
    timeout: float = 300.0
    retries: int = 2
    think: bool | None = False
    keep_alive: str = "10m"

    @property
    def analyst_label(self) -> str:
        """Человекочитаемая подпись аналитика для шапки архива."""
        ctx = self.num_ctx // 1024
        return f"{self.model} • {ctx}k context"


@dataclass(slots=True)
class BuildResult:
    """Итог сборки архива."""

    archive: ChatArchive
    outputs: list[Path] = field(default_factory=list)
    summaries: dict[int, str] = field(default_factory=dict)
    generated_summaries: int = 0
    cached_summaries: int = 0
    failed_summaries: list[int] = field(default_factory=list)
    duration_seconds: float = 0.0
