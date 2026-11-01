"""Summary cache.

Summaries are the slowest part of the pipeline (a local LLM over hundreds of
turns), so every successful result is persisted immediately. An interrupted run
can be resumed from the same place.

File format (version 2)::

    {
      "version": 2,
      "prompt_version": 4,
      "model": "qwen3.5:4b",
      "turns": {
        "1": {"hash": "9f1c...", "summary": "1. Thinking trajectory: ..."}
      }
    }

Legacy caches of the form ``{"1": "text"}`` are still readable and trusted.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

CACHE_VERSION = 2

_ERROR_PREFIXES = ("(ошибка", "(error", "(generation error")


def fingerprint(*parts: Any) -> str:
    """Stable short hash of a turn's content and generation settings."""
    hasher = hashlib.sha1()
    for part in parts:
        hasher.update(str(part).encode("utf-8", errors="replace"))
        hasher.update(b"\x1f")
    return hasher.hexdigest()[:16]


class SummaryCache:
    """Summary storage with atomic writes."""

    def __init__(self, path: str | Path | None) -> None:
        self.path = Path(path) if path else None
        self._turns: dict[str, dict[str, str | None]] = {}
        self._legacy = False
        self.model: str | None = None
        self.prompt_version: int | None = None

    # -- read / write -------------------------------------------------------

    def load(self) -> "SummaryCache":
        if not self.path or not self.path.exists():
            return self
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return self

        if not isinstance(raw, dict):
            return self

        if isinstance(raw.get("turns"), dict):
            self._turns = {
                str(key): self._normalize_entry(value)
                for key, value in raw["turns"].items()
            }
            self.model = raw.get("model")
            self.prompt_version = raw.get("prompt_version")
        else:
            # Legacy flat format: {"1": "summary", ...}
            self._legacy = True
            self._turns = {
                str(key): {"hash": None, "summary": str(value)}
                for key, value in raw.items()
                if not str(key).startswith("_")
            }
        return self

    @staticmethod
    def _normalize_entry(value: Any) -> dict[str, str | None]:
        if isinstance(value, str):
            return {"hash": None, "summary": value}
        if isinstance(value, dict):
            return {
                "hash": value.get("hash"),
                "summary": value.get("summary") or "",
            }
        return {"hash": None, "summary": ""}

    def save(self) -> None:
        if not self.path:
            return
        payload = {
            "version": CACHE_VERSION,
            "prompt_version": self.prompt_version,
            "model": self.model,
            "turns": self._turns,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic write: never leave a half-written file on interruption.
        handle = tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self.path.parent,
            prefix=self.path.name,
            suffix=".tmp",
            delete=False,
        )
        try:
            with handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
            os.replace(handle.name, self.path)
        except BaseException:
            Path(handle.name).unlink(missing_ok=True)
            raise

    # -- access -------------------------------------------------------------

    def get(self, index: int, content_hash: str | None = None) -> str | None:
        entry = self._turns.get(str(index))
        if not entry:
            return None
        summary = (entry.get("summary") or "").strip()
        if not summary or summary.lower().startswith(_ERROR_PREFIXES):
            return None
        stored_hash = entry.get("hash")
        if content_hash and stored_hash and stored_hash != content_hash:
            # The turn changed, the summary is stale.
            return None
        return summary

    def put(self, index: int, summary: str, content_hash: str | None = None) -> None:
        self._turns[str(index)] = {"hash": content_hash, "summary": summary}

    def has(self, index: int, content_hash: str | None = None) -> bool:
        return self.get(index, content_hash) is not None

    def prune(self, keep: int) -> None:
        """Drop entries beyond the current number of turns."""
        for key in [key for key in self._turns if not key.isdigit() or int(key) > keep]:
            del self._turns[key]

    def set_meta(self, *, model: str, prompt_version: int) -> None:
        self.model = model
        self.prompt_version = prompt_version

    def __len__(self) -> int:
        return len(self._turns)

    @property
    def is_legacy(self) -> bool:
        return self._legacy
