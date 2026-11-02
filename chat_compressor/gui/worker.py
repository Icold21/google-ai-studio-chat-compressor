"""Background tasks for the GUI: file probing and archive building."""

from __future__ import annotations

import threading
import traceback

from PyQt6.QtCore import QThread, pyqtSignal

from ..errors import BuildCancelled
from ..i18n import t
from ..models import BuildResult, ChatArchive
from ..parser import ChatParseError, load_chat
from ..pipeline import BuildConfig, ChatCompressorPipeline, ProgressReporter


class ProbeThread(QThread):
    """Parses the selected file in the background so the window stays responsive."""

    probed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, path: str) -> None:
        super().__init__()
        self._path = path

    def run(self) -> None:  # noqa: D401 - Qt method
        try:
            archive = load_chat(self._path)
        except ChatParseError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(t("Could not read the file: {error}", error=exc))
        else:
            self.probed.emit(archive)


class BuildThread(QThread):
    """Runs the pipeline in a worker thread and forwards signals to the UI."""

    progressed = pyqtSignal(float, str)
    logged = pyqtSignal(str)
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(self, config: BuildConfig) -> None:
        super().__init__()
        self._config = config
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:  # noqa: D401 - Qt method
        reporter = ProgressReporter(
            on_log=self.logged.emit,
            on_progress=self.progressed.emit,
            cancel=self._cancel,
        )
        try:
            result: BuildResult = ChatCompressorPipeline(self._config, reporter).run()
        except BuildCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - show everything to the user
            self.logged.emit(traceback.format_exc())
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.succeeded.emit(result)


class OllamaProbeThread(QThread):
    """Checks that Ollama is reachable and returns the installed models."""

    resolved = pyqtSignal(bool, list, str)

    def __init__(self, url: str) -> None:
        super().__init__()
        self._url = url

    def run(self) -> None:  # noqa: D401 - Qt method
        from ..models import OllamaConfig
        from ..ollama import OllamaClient, OllamaError

        client = OllamaClient(OllamaConfig(url=self._url))
        if not client.is_available():
            self.resolved.emit(
                False,
                [],
                t(
                    "No connection to Ollama at {url}. "
                    "Make sure the server is running (`ollama serve`).",
                    url=self._url,
                ),
            )
            return
        try:
            models = client.list_models()
        except OllamaError as exc:
            self.resolved.emit(True, [], str(exc))
            return
        self.resolved.emit(True, models, "")


class ThinkingProbeThread(QThread):
    """Asks Ollama whether the selected model supports the thinking capability."""

    resolved = pyqtSignal(bool, str)

    def __init__(self, url: str, model: str) -> None:
        super().__init__()
        self._url = url
        self._model = model

    def run(self) -> None:  # noqa: D401 - Qt method
        from ..models import OllamaConfig
        from ..ollama import OllamaClient, OllamaError

        if not self._model:
            self.resolved.emit(False, t("This model does not support thinking."))
            return
        client = OllamaClient(OllamaConfig(url=self._url, model=self._model))
        if not client.is_available():
            self.resolved.emit(
                False,
                t(
                    "No connection to Ollama at {url}. "
                    "Make sure the server is running (`ollama serve`).",
                    url=self._url,
                ),
            )
            return
        try:
            supported = client.supports_thinking()
        except OllamaError as exc:
            self.resolved.emit(False, str(exc))
            return
        message = "" if supported else t("This model does not support thinking.")
        self.resolved.emit(supported, message)


def describe_archive(archive: ChatArchive) -> str:
    """Short statistics block shown under the file picker."""
    stats = archive.stats
    tokens = (
        f"<b>{t('Tokens:')}</b> {stats.total_tokens:,} "
        f"({t('input')} {stats.input_tokens:,} / {t('output')} {stats.output_tokens:,}"
    )
    if stats.thinking_tokens:
        tokens += f" / {t('thinking')} {stats.thinking_tokens:,}"
    tokens += ")"

    if archive.start_time and archive.end_time:
        period = f"{archive.start_time:%d.%m.%Y} — {archive.end_time:%d.%m.%Y}"
    else:
        period = "—"

    lines = [
        f"<b>{t('Turns:')}</b> {archive.turn_count} &nbsp;&nbsp;"
        f"<b>{t('Model:')}</b> {archive.model}",
        tokens,
        f"<b>{t('Period:')}</b> {period}",
    ]
    if archive.system_instruction:
        lines.append(f"<b>{t('System instruction:')}</b> {t('present')}")
    if archive.source_size:
        lines.append(
            f"<b>{t('File size:')}</b> {archive.source_size / 1024 / 1024:.1f} MB"
        )
    return "<br/>".join(lines)
