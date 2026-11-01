"""Shared helpers for the exporters."""

from __future__ import annotations

import re

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def escape_xml(text: str) -> str:
    """Escape text for a ReportLab ``Paragraph``."""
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
    """Strip control characters for ``canvas.drawString``."""
    return _CONTROL_CHARS.sub("", text.replace("\t", "    "))


def iter_paragraph_lines(text: str):
    """Yield text lines, keeping blank lines as paragraph separators."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    for line in normalized.split("\n"):
        yield line.replace("\t", "    ").rstrip()
