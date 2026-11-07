"""Domain models shared by the parser, the pipeline and the exporters.

Only data and small derived helpers live here — no file-system access.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .i18n import attachment_phrase

# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Attachment:
    """A media attachment of a message.

    Google AI Studio keeps the actual files on Drive, so the JSON only carries
    identifiers. The archive records the fact and the type of an attachment.
    """

    kind: str = "file"
    file_id: str | None = None
    token_count: int = 0

    @property
    def label(self) -> str:
        return attachment_phrase(self.kind, 1)


def describe_attachments(attachments: list[Attachment]) -> str:
    """Short human-readable summary such as "1 document, 2 images"."""
    if not attachments:
        return ""
    counts: dict[str, int] = {}
    for item in attachments:
        counts[item.kind] = counts.get(item.kind, 0) + 1
    return ", ".join(attachment_phrase(kind, count) for kind, count in counts.items())


# ---------------------------------------------------------------------------
# Turns and archive
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Turn:
    """One dialogue pair: the user's message and the model's response."""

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
    """Token counters — the same numbers the AI Studio UI shows."""

    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.thinking_tokens


@dataclass(slots=True)
class ChatArchive:
    """A fully parsed conversation."""

    turns: list[Turn]
    model: str = "Gemini (Google AI Studio)"
    title: str = "Conversation archive"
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
        """Split turns into the main part and the trailing ``count`` turns."""
        if count <= 0:
            return list(self.turns), []
        if count >= len(self.turns):
            return [], list(self.turns)
        return self.turns[:-count], self.turns[-count:]


# ---------------------------------------------------------------------------
# Build settings
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class LayoutOptions:
    """Visual and textual parameters of the archive."""

    user_name: str = "User"
    assistant_name: str = "Assistant"
    title: str = "Conversation archive"
    subtitle: str = ""
    analyst_label: str = ""
    mode: str = "standard"  # "standard" | "extended" | "raw"
    include_system_instruction: bool = True

    @property
    def is_extended(self) -> bool:
        return self.mode == "extended"

    @property
    def is_raw(self) -> bool:
        return self.mode == "raw"


@dataclass(slots=True)
class OllamaConfig:
    """Settings of the local analyst model."""

    url: str = "http://localhost:11434"
    model: str = "qwen3.5:4b"
    num_ctx: int = 8192
    temperature: float = 0.2
    top_p: float = 0.95
    num_predict: int = 600
    timeout: float = 300.0
    retries: int = 2
    think: bool | None = False
    thinking_budget: int = 2048
    keep_alive: str = "10m"

    @property
    def analyst_label(self) -> str:
        """Human-readable analyst signature for the archive header."""
        ctx = self.num_ctx // 1024
        return f"{self.model} • {ctx}k context"


@dataclass(slots=True)
class BuildResult:
    """Outcome of a build run."""

    archive: ChatArchive
    outputs: list[Path] = field(default_factory=list)
    summaries: dict[int, str] = field(default_factory=dict)
    generated_summaries: int = 0
    cached_summaries: int = 0
    failed_summaries: list[int] = field(default_factory=list)
    duration_seconds: float = 0.0
    source_tokens: int = 0
    archive_tokens: int = 0

    @property
    def compression_ratio(self) -> float:
        """How many times smaller the archive is, estimated from its text."""
        if self.archive_tokens <= 0:
            return 0.0
        return self.source_tokens / self.archive_tokens
