"""Shared exceptions."""

from __future__ import annotations

from .i18n import t


class CompressorError(RuntimeError):
    """Base error that is safe to show to the user."""


class BlockedError(CompressorError):
    """An action is blocked by the current settings (e.g. Ollama is down)."""


class BuildCancelled(CompressorError):
    """The build was interrupted by the user."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or t("Build cancelled."))
