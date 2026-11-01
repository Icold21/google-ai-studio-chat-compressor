"""Фоновые задачи GUI: разбор файла и сборка архива."""

from __future__ import annotations

import threading
import traceback

from PyQt6.QtCore import QThread, pyqtSignal

from ..errors import BuildCancelled
from ..models import BuildResult, ChatArchive
from ..parser import ChatParseError, load_chat
from ..pipeline import BuildConfig, ChatCompressorPipeline, ProgressReporter


class ProbeThread(QThread):
    """Разбирает выбранный файл в фоне, чтобы окно не подвисало."""

    probed = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, path: str) -> None:
        super().__init__()
        self._path = path

    def run(self) -> None:  # noqa: D401 - метод Qt
        try:
            archive = load_chat(self._path)
        except ChatParseError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"Не удалось прочитать файл: {exc}")
        else:
            self.probed.emit(archive)


class BuildThread(QThread):
    """Выполняет пайплайн в отдельном потоке и пробрасывает сигналы в UI."""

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

    def run(self) -> None:  # noqa: D401 - метод Qt
        reporter = ProgressReporter(
            on_log=self.logged.emit,
            on_progress=self.progressed.emit,
            cancel=self._cancel,
        )
        try:
            result: BuildResult = ChatCompressorPipeline(self._config, reporter).run()
        except BuildCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - показываем пользователю всё
            self.logged.emit(traceback.format_exc())
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.succeeded.emit(result)


class OllamaProbeThread(QThread):
    """Проверяет доступность Ollama и список моделей."""

    resolved = pyqtSignal(bool, list, str)

    def __init__(self, url: str) -> None:
        super().__init__()
        self._url = url

    def run(self) -> None:  # noqa: D401 - метод Qt
        from ..models import OllamaConfig
        from ..ollama import OllamaClient, OllamaError

        client = OllamaClient(OllamaConfig(url=self._url))
        if not client.is_available():
            self.resolved.emit(False, [], f"Нет соединения с {self._url}")
            return
        try:
            models = client.list_models()
        except OllamaError as exc:
            self.resolved.emit(True, [], str(exc))
            return
        self.resolved.emit(True, models, "")


def describe_archive(archive: ChatArchive) -> str:
    """Короткая статистика для панели под полем ввода."""
    stats = archive.stats
    lines = [
        f"<b>Реплик:</b> {archive.turn_count} &nbsp;&nbsp;"
        f"<b>Модель:</b> {archive.model}",
        f"<b>Токены:</b> {stats.total_tokens:,} "
        f"(вход {stats.input_tokens:,} / выход {stats.output_tokens:,}"
        + (f" / thinking {stats.thinking_tokens:,}" if stats.thinking_tokens else "")
        + ")",
        f"<b>Период:</b> {archive.start_time:%d.%m.%Y} — {archive.end_time:%d.%m.%Y}"
        if archive.start_time and archive.end_time
        else "<b>Период:</b> —",
    ]
    if archive.system_instruction:
        lines.append("<b>Системная инструкция:</b> есть")
    if archive.source_size:
        lines.append(f"<b>Размер файла:</b> {archive.source_size / 1024 / 1024:.1f} МБ")
    return "<br/>".join(lines)
