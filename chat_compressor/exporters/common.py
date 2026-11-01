"""Общие помощники экспортёров."""

from __future__ import annotations

import re

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def escape_xml(text: str) -> str:
    """Экранирует текст для ReportLab ``Paragraph``."""
    if not text:
        return ""
    cleaned = _CONTROL_CHARS.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    return (
        cleaned.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\t", "    ")
    )


def safe_text(text: str) -> str:
    """Убирает управляющие символы для canvas.drawString."""
    return _CONTROL_CHARS.sub("", text.replace("\t", "    "))


def iter_paragraph_lines(text: str):
    """Разбивает текст на строки, сохраняя пустые строки как разделители."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    for line in normalized.split("\n"):
        yield line.replace("\t", "    ").rstrip()
