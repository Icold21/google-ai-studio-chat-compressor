"""Минимальный клиент Ollama на стандартной библиотеке.

Никаких внешних зависимостей: только ``urllib``. Генерация идёт потоком
(``stream: true``), поэтому кнопка «Остановить» в GUI срабатывает почти сразу,
а не после того, как модель договорит абзац.
"""

from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request
from typing import Any, Iterator

from .errors import BuildCancelled, CompressorError
from .models import OllamaConfig


class OllamaError(CompressorError):
    """Ollama недоступна или вернула ошибку."""


class OllamaClient:
    def __init__(self, config: OllamaConfig) -> None:
        self.config = config
        self.base_url = config.url.rstrip("/")

    # -- служебные запросы --------------------------------------------------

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
            except Exception:  # noqa: BLE001 - тело ошибки не критично
                pass
            raise OllamaError(f"Ollama ответила ошибкой {exc.code}: {detail}".strip()) from exc
        except urllib.error.URLError as exc:
            raise OllamaError(
                f"Нет соединения с Ollama по адресу {self.base_url}. "
                "Проверьте, что сервер запущен (команда `ollama serve`)."
            ) from exc
        except socket.timeout as exc:
            raise OllamaError(f"Ollama не ответила за {timeout:.0f} секунд.") from exc

    def is_available(self, timeout: float = 3.0) -> bool:
        try:
            with self._open("/api/tags", timeout=timeout) as response:
                return response.status == 200
        except (OllamaError, OSError):
            return False

    def list_models(self, timeout: float = 5.0) -> list[str]:
        """Возвращает имена локально установленных моделей."""
        with self._open("/api/tags", timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = payload.get("models") or []
        names = []
        for item in models:
            name = item.get("name") or item.get("model")
            if name:
                names.append(str(name))
        return sorted(names, key=str.lower)

    # -- генерация ----------------------------------------------------------

    def generate(
        self,
        prompt: str,
        system: str,
        *,
        cancel: threading.Event | None = None,
    ) -> str:
        """Один запрос к модели. Возвращает текст ответа."""
        options: dict[str, Any] = {
            "num_ctx": int(self.config.num_ctx),
            "temperature": float(self.config.temperature),
            "top_p": float(self.config.top_p),
            "num_predict": int(self.config.num_predict),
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
                thought = event.get("thinking") or ""
                if thought:
                    thoughts.append(thought)
                if event.get("done"):
                    break

        text = "".join(chunks).strip()
        if not text and thoughts:
            # Некоторые модели (например, qwen3.5) при включённом thinking
            # расходуют весь num_predict на рассуждения и оставляют ответ пустым.
            raise OllamaError(
                "Модель вернула только рассуждения (thinking) и пустой ответ. "
                "Отключите thinking (по умолчанию он выключен) или увеличьте лимит ответа."
            )
        if not text:
            raise OllamaError(
                "Модель вернула пустой ответ. Проверьте, что она установлена: "
                f"`ollama pull {self.config.model}`."
            )
        return text


def iter_models(config: OllamaConfig) -> Iterator[str]:
    """Удобный генератор для CLI (--list-models)."""
    yield from OllamaClient(config).list_models()
