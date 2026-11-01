"""Общие исключения утилиты."""

from __future__ import annotations


class CompressorError(RuntimeError):
    """Базовая ошибка, которую имеет смысл показать пользователю."""


class BlockedError(CompressorError):
    """Действие заблокировано настройками (например, нет Ollama)."""


class BuildCancelled(CompressorError):
    """Сборка прервана пользователем."""

    def __init__(self, message: str = "Сборка отменена.") -> None:
        super().__init__(message)
