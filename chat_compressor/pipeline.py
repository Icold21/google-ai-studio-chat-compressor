"""Оркестрация сборки архива."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .cache import SummaryCache
from .errors import BuildCancelled, CompressorError
from .exporters import MarkdownExporter, PdfExporter
from .models import (
    BuildResult,
    ChatArchive,
    LayoutOptions,
    OllamaConfig,
    Turn,
)
from .ollama import OllamaClient, OllamaError
from .parser import ChatParseError, format_datetime, load_chat
from .summarizer import PROMPT_VERSION, Summarizer, build_finale_context

SUPPORTED_FORMATS = ("pdf", "md")
MAX_CONSECUTIVE_FAILURES = 5


@dataclass(slots=True)
class BuildConfig:
    input_path: Path
    output_path: Path
    formats: tuple[str, ...] = ("pdf",)
    layout: LayoutOptions = field(default_factory=LayoutOptions)
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    finale_turns: int = 2
    cache_path: Path | None = None
    use_cache: bool = True
    to_local: bool = True

    @property
    def mode(self) -> str:
        return self.layout.mode

    @property
    def base_stem(self) -> str:
        return self.output_path.with_suffix("").name

    def path_for(self, fmt: str) -> Path:
        suffix = ".md" if fmt == "md" else ".pdf"
        return self.output_path.with_name(f"{self.base_stem}{suffix}")

    def resolved_cache_path(self) -> Path:
        if self.cache_path:
            return self.cache_path
        return self.output_path.with_name(f"{self.base_stem}_summaries_cache.json")


@dataclass(slots=True)
class ProgressReporter:
    """Колбэки для CLI и GUI. Все поля необязательны."""

    on_log: Callable[[str], None] | None = None
    on_progress: Callable[[float, str], None] | None = None
    cancel: threading.Event | None = field(default_factory=threading.Event)

    def log(self, message: str) -> None:
        if self.on_log:
            self.on_log(message)

    def progress(self, percent: float, message: str = "") -> None:
        if self.on_progress:
            self.on_progress(max(0.0, min(100.0, percent)), message)

    def check_cancelled(self) -> None:
        if self.cancel is not None and self.cancel.is_set():
            raise BuildCancelled()


class ChatCompressorPipeline:
    def __init__(self, config: BuildConfig, reporter: ProgressReporter | None = None) -> None:
        self.config = config
        self.reporter = reporter or ProgressReporter()

    # -- вспомогательные ----------------------------------------------------

    def _check_formats(self) -> tuple[str, ...]:
        formats = tuple(dict.fromkeys(f.lower() for f in self.config.formats))
        if not formats:
            raise CompressorError("Не выбран ни один формат вывода.")
        unknown = [fmt for fmt in formats if fmt not in SUPPORTED_FORMATS]
        if unknown:
            raise CompressorError(
                f"Неизвестный формат: {', '.join(unknown)}. Доступно: pdf, md."
            )
        return formats

    def _prepare_ollama(self) -> OllamaClient:
        client = OllamaClient(self.config.ollama)
        self.reporter.log(f"Проверяю Ollama: {self.config.ollama.url}")
        if not client.is_available():
            raise OllamaError(
                "Ollama недоступна. Запустите сервер (`ollama serve`) или включите "
                "стандартный режим без локальной модели."
            )
        try:
            models = client.list_models()
        except OllamaError:
            models = []
        if models and self.config.ollama.model not in models:
            raise OllamaError(
                f"Модель «{self.config.ollama.model}» не найдена в Ollama. "
                f"Установите её командой `ollama pull {self.config.ollama.model}`. "
                f"Доступные модели: {', '.join(models)}."
            )
        return client

    # -- основной сценарий --------------------------------------------------

    def run(self) -> BuildResult:
        started = time.perf_counter()
        formats = self._check_formats()
        config = self.config

        self.reporter.progress(1, "Читаю файл чата…")
        self.reporter.log(f"Читаю чат: {config.input_path}")
        archive = load_chat(config.input_path, to_local=config.to_local)
        if not archive.turns:
            raise ChatParseError(
                "В файле не нашлось ни одной реплики. Проверьте, что это JSON из Google AI Studio."
            )

        self.reporter.log(
            f"Найдено реплик: {archive.turn_count} • "
            f"токенов: {archive.stats.total_tokens:,} "
            f"(вход {archive.stats.input_tokens:,} / выход {archive.stats.output_tokens:,})"
        )
        self.reporter.log(
            f"Период: {format_datetime(archive.start_time)} — {format_datetime(archive.end_time)}"
        )
        self.reporter.progress(4, "Файл разобран")

        main_turns, finale_turns = archive.split_finale(config.finale_turns)
        if not main_turns:
            self.reporter.log(
                "Все реплики попали в финальный блок — основная часть останется пустой."
            )

        summaries: dict[int, str] = {}
        generated = 0
        cached = 0
        failed: list[int] = []

        if config.layout.is_extended and main_turns:
            summaries, generated, cached, failed = self._summarize(
                archive, main_turns, finale_turns
            )
        elif not config.layout.is_extended:
            self.reporter.log("Стандартный режим: ответы модели заменяются заглушками.")

        # -- экспорт --
        outputs: list[Path] = []
        exporters: list[tuple[str, object]] = []
        if "pdf" in formats:
            exporters.append(("pdf", PdfExporter(config.layout)))
        if "md" in formats:
            exporters.append(("md", MarkdownExporter(config.layout)))

        export_start = 87.0
        span = (98.0 - export_start) / max(len(exporters), 1)
        for index, (fmt, exporter) in enumerate(exporters):
            self.reporter.check_cancelled()
            target = config.path_for(fmt)
            label = "PDF" if fmt == "pdf" else "Markdown"
            self.reporter.log(f"Собираю {label}: {target}")
            self.reporter.progress(export_start + index * span, f"Сборка {label}…")

            def report(done: int, total: int, _base=export_start + index * span, _span=span) -> None:
                share = done / max(total, 1)
                self.reporter.progress(_base + share * _span, f"Сборка {label}…")

            exporter.export(  # type: ignore[attr-defined]
                archive,
                main_turns,
                finale_turns,
                summaries,
                target,
                progress=report,
                cancel=self.reporter.cancel,
            )
            outputs.append(target)

        elapsed = time.perf_counter() - started
        self.reporter.progress(100, "Готово")
        self.reporter.log(f"Готово за {elapsed:.1f} с.")

        if generated or cached:
            self.reporter.log(
                f"Саммари: новых {generated}, из кэша {cached}"
                + (f", ошибок {len(failed)}" if failed else "")
            )

        return BuildResult(
            archive=archive,
            outputs=outputs,
            summaries=summaries,
            generated_summaries=generated,
            cached_summaries=cached,
            failed_summaries=failed,
            duration_seconds=elapsed,
        )

    # -- саммари ------------------------------------------------------------

    def _summarize(
        self,
        archive: ChatArchive,
        main_turns: list[Turn],
        finale_turns: list[Turn],
    ) -> tuple[dict[int, str], int, int, list[int]]:
        config = self.config
        client = self._prepare_ollama()

        if not config.layout.analyst_label:
            config.layout.analyst_label = config.ollama.analyst_label

        cache_path = config.resolved_cache_path()
        cache = SummaryCache(cache_path if config.use_cache else None).load()
        cache.set_meta(model=config.ollama.model, prompt_version=PROMPT_VERSION)
        if config.use_cache:
            self.reporter.log(f"Кэш саммари: {cache_path} ({len(cache)} записей)")

        summarizer = Summarizer(
            config.ollama,
            config.layout,
            finale_context=build_finale_context(finale_turns),
            cancel=self.reporter.cancel,
            client=client,
        )

        summaries: dict[int, str] = {}
        generated = 0
        cached = 0
        failed: list[int] = []
        consecutive_failures = 0
        total = len(main_turns)

        for index, turn in enumerate(main_turns, 1):
            self.reporter.check_cancelled()
            content_hash = summarizer.content_hash(turn)
            cached_summary = cache.get(index, content_hash) if config.use_cache else None
            if cached_summary:
                summaries[index] = cached_summary
                cached += 1
                percent = 5 + (index / total) * 80
                self.reporter.progress(percent, f"Саммари {index} из {total} (кэш)")
                continue

            percent = 5 + ((index - 1) / total) * 80
            self.reporter.progress(percent, f"Саммари {index} из {total}…")
            self.reporter.log(f"[{index}/{total}] Анализирую реплику…")

            try:
                summary = summarizer.summarize(turn)
            except BuildCancelled:
                raise
            except OllamaError as exc:
                failed.append(index)
                consecutive_failures += 1
                self.reporter.log(f"[{index}/{total}] Ошибка: {exc}")
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    raise OllamaError(
                        f"{consecutive_failures} ошибок подряд — останавливаюсь. "
                        f"Последняя: {exc}"
                    ) from exc
                continue

            consecutive_failures = 0
            summaries[index] = summary
            generated += 1
            if config.use_cache:
                cache.put(index, summary, content_hash)
                cache.prune(total)
                cache.save()

        self.reporter.progress(86, "Саммари готовы")
        if main_turns and not summaries and failed:
            raise OllamaError(
                "Ни одной выжимки получить не удалось. Проверьте модель и повторите запуск — "
                "кэш пуст, поэтому сборка с заглушками была бы бессмысленной."
            )
        return summaries, generated, cached, failed


def probe_chat(path: str | Path, *, to_local: bool = True) -> ChatArchive:
    """Быстрый разбор без генерации — для статистики в GUI и CLI."""
    return load_chat(path, to_local=to_local)
