"""Build orchestration."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .cache import SummaryCache
from .errors import BuildCancelled, CompressorError
from .exporters import MarkdownExporter, PdfExporter
from .i18n import set_language, t
from .models import (
    BuildResult,
    ChatArchive,
    LayoutOptions,
    OllamaConfig,
    Turn,
)
from .ollama import OllamaClient, OllamaError
from .parser import ChatParseError, format_datetime, load_chat
from .summarizer import PROMPT_VERSION, Summarizer, build_finale_context, estimate_tokens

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
    language: str = "en"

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
    """Callbacks for the CLI and the GUI. Every field is optional."""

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

    # -- helpers ------------------------------------------------------------

    def _check_formats(self) -> tuple[str, ...]:
        formats = tuple(dict.fromkeys(f.lower() for f in self.config.formats))
        if not formats:
            raise CompressorError(t("No output format selected."))
        unknown = [fmt for fmt in formats if fmt not in SUPPORTED_FORMATS]
        if unknown:
            raise CompressorError(
                t(
                    "Unknown format: {formats}. Available: pdf, md.",
                    formats=", ".join(unknown),
                )
            )
        return formats

    def _prepare_ollama(self) -> OllamaClient:
        client = OllamaClient(self.config.ollama)
        self.reporter.log(t("Checking Ollama: {url}", url=self.config.ollama.url))
        if not client.is_available():
            raise OllamaError(
                t(
                    "Ollama is unavailable. Start the server (`ollama serve`) "
                    "or switch to standard mode."
                )
            )
        try:
            models = client.list_models()
        except OllamaError:
            models = []
        if models and self.config.ollama.model not in models:
            raise OllamaError(
                t(
                    "Model “{model}” was not found in Ollama. "
                    "Install it with `ollama pull {model}`. Available models: {models}.",
                    model=self.config.ollama.model,
                    models=", ".join(models),
                )
            )
        if self.config.ollama.think and not client.supports_thinking():
            raise OllamaError(
                t(
                    "Model “{model}” does not support thinking. "
                    "Disable it or choose a model with the thinking capability.",
                    model=self.config.ollama.model,
                )
            )
        return client

    # -- main scenario ------------------------------------------------------

    def run(self) -> BuildResult:
        set_language(self.config.language)
        started = time.perf_counter()
        formats = self._check_formats()
        config = self.config

        self.reporter.progress(1, t("Parsing…"))
        self.reporter.log(t("Reading chat: {path}", path=config.input_path))
        archive = load_chat(config.input_path, to_local=config.to_local)
        if not archive.turns:
            raise ChatParseError(
                t(
                    "The file contains no turns. "
                    "Make sure it is a Google AI Studio JSON export."
                )
            )

        self.reporter.log(
            t(
                "Found {turns} turns • tokens: {total:,} (input {input:,} / output {output:,})",
                turns=archive.turn_count,
                total=archive.stats.total_tokens,
                input=archive.stats.input_tokens,
                output=archive.stats.output_tokens,
            )
        )
        self.reporter.log(
            t(
                "Period: {start} — {end}",
                start=format_datetime(archive.start_time),
                end=format_datetime(archive.end_time),
            )
        )
        self.reporter.progress(4, t("File parsed"))

        if config.layout.is_raw:
            # Raw mode is a plain readable copy: every turn is rendered in
            # order, so a separate finale section would only duplicate it.
            main_turns, finale_turns = list(archive.turns), []
            self.reporter.log(
                t("Raw mode: the whole dialogue is rendered verbatim.")
            )
        else:
            main_turns, finale_turns = archive.split_finale(config.finale_turns)
            if not main_turns:
                self.reporter.log(
                    t("All turns fell into the final block — the main part will be empty.")
                )

        summaries: dict[int, str] = {}
        generated = 0
        cached = 0
        failed: list[int] = []

        if config.layout.is_extended and main_turns:
            summaries, generated, cached, failed = self._summarize(
                archive, main_turns, finale_turns
            )
        elif not config.layout.is_extended and not config.layout.is_raw:
            self.reporter.log(
                t("Standard mode: model responses are replaced with placeholders.")
            )

        source_tokens = archive.stats.total_tokens
        if config.layout.is_raw:
            # Raw mode preserves the dialogue content; any extra tokens in the
            # file are protocol formatting, not compression.
            archive_tokens = source_tokens
            compression_ratio = 1.0 if source_tokens else 0.0
        else:
            # Estimate the archive size from the Markdown representation: it is
            # format-independent, includes the protocol overhead and uses the
            # same text the user would get in a .md export.
            metrics_text = MarkdownExporter(config.layout).render(
                archive, main_turns, finale_turns, summaries, cancel=self.reporter.cancel
            )
            archive_tokens = estimate_tokens(metrics_text)
            compression_ratio = (
                source_tokens / archive_tokens if archive_tokens else 0.0
            )
        if archive_tokens:
            self.reporter.log(
                t(
                    "Compression: {source:,} → ≈{archive:,} tokens ({ratio:.1f}×)",
                    source=source_tokens,
                    archive=archive_tokens,
                    ratio=compression_ratio,
                )
            )

        # -- export --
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
            self.reporter.log(t("Building {label}: {path}", label=label, path=target))
            self.reporter.progress(
                export_start + index * span, t("Building {label}…", label=label)
            )

            def report(
                done: int,
                total: int,
                _base: float = export_start + index * span,
                _span: float = span,
                _label: str = label,
            ) -> None:
                share = done / max(total, 1)
                self.reporter.progress(
                    _base + share * _span, t("Building {label}…", label=_label)
                )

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
        self.reporter.progress(100, t("Done"))
        self.reporter.log(t("Done in {seconds:.1f} s.", seconds=elapsed))

        if generated or cached:
            self.reporter.log(
                t(
                    "Summaries: {generated} new, {cached} cached, {failed} failed",
                    generated=generated,
                    cached=cached,
                    failed=len(failed),
                )
            )

        return BuildResult(
            archive=archive,
            outputs=outputs,
            summaries=summaries,
            generated_summaries=generated,
            cached_summaries=cached,
            failed_summaries=failed,
            duration_seconds=elapsed,
            source_tokens=source_tokens,
            archive_tokens=archive_tokens,
        )

    # -- summaries ----------------------------------------------------------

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
            self.reporter.log(
                t(
                    "Summary cache: {path} ({count} entries)",
                    path=cache_path,
                    count=len(cache),
                )
            )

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
                self.reporter.progress(
                    percent, t("Summaries {index} of {total} (cache)", index=index, total=total)
                )
                continue

            percent = 5 + ((index - 1) / total) * 80
            self.reporter.progress(
                percent, t("Summaries {index} of {total}…", index=index, total=total)
            )
            self.reporter.log(
                t("[{index}/{total}] Analyzing turn…", index=index, total=total)
            )

            try:
                summary = summarizer.summarize(turn)
            except BuildCancelled:
                raise
            except OllamaError as exc:
                failed.append(index)
                consecutive_failures += 1
                self.reporter.log(
                    t("[{index}/{total}] Error: {error}", index=index, total=total, error=exc)
                )
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    raise OllamaError(
                        t(
                            "{count} errors in a row — stopping. Last one: {error}",
                            count=consecutive_failures,
                            error=exc,
                        )
                    ) from exc
                continue

            consecutive_failures = 0
            summaries[index] = summary
            generated += 1
            if config.use_cache:
                cache.put(index, summary, content_hash)
                cache.prune(total)
                cache.save()

        self.reporter.progress(86, t("Summaries are ready"))
        if main_turns and not summaries and failed:
            raise OllamaError(
                t(
                    "No summaries could be generated. Check the model and try again — "
                    "the cache is empty, so an archive of placeholders would be meaningless."
                )
            )
        return summaries, generated, cached, failed


def probe_chat(path: str | Path, *, to_local: bool = True) -> ChatArchive:
    """Fast parse without generation — used for stats in the GUI and CLI."""
    return load_chat(path, to_local=to_local)
