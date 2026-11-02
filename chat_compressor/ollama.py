"""Minimal Ollama client built on the standard library.

No external dependencies: only ``urllib``. Generation is streamed
(``stream: true``), so the GUI "Stop" button reacts within a fraction of a
second instead of waiting for the model to finish a paragraph.
"""

from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request
from typing import Any, Iterator

from .errors import BuildCancelled, CompressorError
from .i18n import t
from .models import OllamaConfig


class OllamaError(CompressorError):
    """Ollama is unreachable or returned an error."""


class OllamaClient:
    def __init__(self, config: OllamaConfig) -> None:
        self.config = config
        self.base_url = config.url.rstrip("/")

    # -- service requests ---------------------------------------------------

    def _open(self, path: str, payload: dict[str, Any] | None = None, *, timeout: float) -> Any:
        url = f"{self.base_url}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")
                detail = json.loads(body).get("error", body)
            except Exception:  # noqa: BLE001 - the error body is optional
                pass
            raise OllamaError(
                t("Ollama responded with HTTP {code}: {detail}", code=exc.code, detail=detail).strip()
            ) from exc
        except urllib.error.URLError as exc:
            raise OllamaError(
                t(
                    "No connection to Ollama at {url}. "
                    "Make sure the server is running (`ollama serve`).",
                    url=self.base_url,
                )
            ) from exc
        except socket.timeout as exc:
            raise OllamaError(
                t("Ollama did not respond within {timeout:.0f} seconds.", timeout=timeout)
            ) from exc

    def is_available(self, timeout: float = 3.0) -> bool:
        try:
            with self._open("/api/tags", timeout=timeout) as response:
                return response.status == 200
        except (OllamaError, OSError):
            return False

    def list_models(self, timeout: float = 5.0) -> list[str]:
        """Return the names of locally installed models."""
        with self._open("/api/tags", timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = payload.get("models") or []
        names = []
        for item in models:
            name = item.get("name") or item.get("model")
            if name:
                names.append(str(name))
        return sorted(names, key=str.lower)

    def supports_thinking(self, timeout: float = 10.0) -> bool:
        """Return True when the model advertises the ``thinking`` capability."""
        try:
            with self._open(
                "/api/show", {"model": self.config.model}, timeout=timeout
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except OllamaError:
            return False
        capabilities = payload.get("capabilities") or []
        return "thinking" in capabilities or bool(payload.get("thinking"))

    # -- generation ---------------------------------------------------------

    def generate(
        self,
        prompt: str,
        system: str,
        *,
        cancel: threading.Event | None = None,
    ) -> str:
        """Run a single request and return the response text."""
        thinking = bool(self.config.think)
        # Ollama counts thinking tokens towards num_predict. When thinking is
        # enabled, reserve a separate budget for it so the visible response
        # still gets the full num_predict limit.
        total_predict = int(self.config.num_predict)
        if thinking:
            total_predict += max(0, int(self.config.thinking_budget))

        options: dict[str, Any] = {
            "num_ctx": int(self.config.num_ctx),
            "temperature": float(self.config.temperature),
            "top_p": float(self.config.top_p),
            "num_predict": total_predict,
        }
        payload: dict[str, Any] = {
            "model": self.config.model,
            "prompt": prompt,
            "system": system,
            "stream": True,
            "options": options,
            "keep_alive": self.config.keep_alive,
        }
        if self.config.think is not None:
            payload["think"] = bool(self.config.think)

        last_error: Exception | None = None
        for attempt in range(self.config.retries + 1):
            if cancel is not None and cancel.is_set():
                raise BuildCancelled()
            try:
                return self._generate_once(payload, cancel=cancel)
            except BuildCancelled:
                raise
            except OllamaError as exc:
                last_error = exc
                if attempt >= self.config.retries:
                    break
        assert last_error is not None
        raise last_error

    def _generate_once(
        self, payload: dict[str, Any], *, cancel: threading.Event | None
    ) -> str:
        chunks: list[str] = []
        thoughts: list[str] = []
        answer_pieces = 0
        thinking = bool(self.config.think)
        with self._open("/api/generate", payload, timeout=self.config.timeout) as response:
            for raw_line in response:
                if cancel is not None and cancel.is_set():
                    raise BuildCancelled()
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("error"):
                    raise OllamaError(str(event["error"]))
                piece = event.get("response") or ""
                if piece:
                    chunks.append(piece)
                    answer_pieces += 1
                    # With thinking enabled the stream starts with reasoning.
                    # Enforce num_predict on the visible answer only, so the
                    # thinking prefix does not eat the response budget.
                    if thinking and answer_pieces >= int(self.config.num_predict):
                        break
                thought = event.get("thinking") or ""
                if thought:
                    thoughts.append(thought)
                if event.get("done"):
                    break

        text = "".join(chunks).strip()
        if not text and thoughts:
            # Some models (e.g. qwen3.5) spend the whole num_predict budget on
            # reasoning and leave the response empty when thinking is enabled.
            raise OllamaError(
                t(
                    "The model returned only reasoning (thinking) and an empty response. "
                    "Disable thinking (it is off by default) or increase the response limit."
                )
            )
        if not text:
            raise OllamaError(
                t(
                    "The model returned an empty response. Make sure it is installed: "
                    "`ollama pull {model}`.",
                    model=self.config.model,
                )
            )
        return text


def iter_models(config: OllamaConfig) -> Iterator[str]:
    """Convenience generator for the CLI (--list-models)."""
    yield from OllamaClient(config).list_models()
