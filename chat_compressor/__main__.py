"""Запуск через ``python -m chat_compressor``."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    # Без аргументов удобнее открыть GUI: пользователь просто запустил пакет.
    arguments = sys.argv[1:] or ["--gui"]
    raise SystemExit(main(arguments))
