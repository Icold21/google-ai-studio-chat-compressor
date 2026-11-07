"""Command-line interface."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .errors import BuildCancelled
from .i18n import set_language, t
from .models import LayoutOptions, OllamaConfig
from .parser import ChatParseError, format_datetime
from .pipeline import BuildConfig, ChatCompressorPipeline, ProgressReporter, probe_chat


def _configure_console() -> None:
    """Windows consoles may use cp1251 — switch the streams to UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat-compressor",
        description=(
            "Compress a long Google AI Studio conversation into PDF or Markdown. "
            "The standard mode replaces responses with placeholders; the extended "
            "mode builds meta-summaries with a local Ollama model; the raw mode "
            "renders the whole dialogue verbatim."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=__version__)

    source = parser.add_argument_group("source and output")
    source.add_argument("-i", "--input", required=False, help="chat JSON file from Google AI Studio")
    source.add_argument("-o", "--output", help="base output path (default: <chat>_archive.pdf)")
    source.add_argument("--formats", default="pdf", help="comma-separated formats: pdf, md")
    source.add_argument("--finale", type=int, default=2, help="how many trailing turns go to the finale (ignored in raw mode)")
    source.add_argument("--cache", help="path to the summary cache")
    source.add_argument("--no-cache", action="store_true", help="do not read or write the cache")

    mode = parser.add_argument_group("mode")
    mode.add_argument(
        "--mode",
        choices=("standard", "extended", "raw"),
        default="standard",
        help="standard, extended (Ollama) or raw (full dialogue without compression)",
    )
    mode.add_argument("--ollama-url", default="http://localhost:11434")
    mode.add_argument("--model", default="qwen3.5:4b", help="Ollama model for the extended mode")
    mode.add_argument("--num-ctx", type=int, default=8192, help="model context size")
    mode.add_argument("--temperature", type=float, default=0.2)
    mode.add_argument("--num-predict", type=int, default=600, help="analyst response limit in tokens")
    mode.add_argument(
        "--think",
        action="store_true",
        help=(
            "allow the analyst model to think before answering "
            "(only for models with thinking support; the response limit applies after thinking)"
        ),
    )

    archive = parser.add_argument_group("archive layout")
    archive.add_argument("--user-name", default="User")
    archive.add_argument("--assistant-name", default="Assistant")
    archive.add_argument("--title", help="archive title (default: the chat file name)")
    archive.add_argument("--analyst", help="analyst signature (default: model name and context)")
    archive.add_argument(
        "--no-system-instruction",
        action="store_true",
        help="omit the original system instruction from the archive (it can strongly steer a reader model)",
    )

    extra = parser.add_argument_group("misc")
    extra.add_argument("--stats", action="store_true", help="only print file statistics")
    extra.add_argument("--list-models", action="store_true", help="list models installed in Ollama")
    extra.add_argument("--quiet", action="store_true", help="do not print the build log")
    extra.add_argument("--utc", action="store_true", help="show UTC instead of local time")
    extra.add_argument("--lang", choices=("en", "ru"), default="en", help="language of messages and the archive")
    extra.add_argument("--gui", action="store_true", help="open the graphical interface")
    return parser


def _print_stats(path: Path, *, to_local: bool = True) -> int:
    try:
        archive = probe_chat(path, to_local=to_local)
    except ChatParseError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    stats = archive.stats
    print("=" * 68)
    print("  CHAT STATISTICS")
    print("=" * 68)
    print(f"  File            : {path}")
    print(f"  Size            : {archive.source_size / 1024 / 1024:.2f} MB")
    print(f"  Model           : {archive.model}")
    print(f"  Turns           : {archive.turn_count}")
    print(f"  First message   : {format_datetime(archive.start_time)}")
    print(f"  Last message    : {format_datetime(archive.end_time)}")
    print("-" * 68)
    print(f"  Input tokens    : {stats.input_tokens:,}")
    print(f"  Output tokens   : {stats.output_tokens:,}")
    if stats.thinking_tokens:
        print(f"  Thinking tokens : {stats.thinking_tokens:,}")
    print(f"  Total tokens    : {stats.total_tokens:,}")
    if archive.system_instruction:
        print(f"  System instruction: {len(archive.system_instruction)} chars")
    print("=" * 68)
    return 0


def _make_progress(quiet: bool):
    try:
        from tqdm import tqdm
    except ImportError:
        tqdm = None

    if quiet or tqdm is None:
        def report_log(message: str) -> None:
            if not quiet:
                print(message)

        return report_log, (lambda percent, message: None), (lambda: None)

    bar = tqdm(
        total=100,
        desc="Build",
        unit="%",
        dynamic_ncols=True,
        leave=True,
        disable=not sys.stderr.isatty(),
    )

    def report_progress(percent: float, message: str) -> None:
        bar.n = int(percent)
        if message:
            bar.set_description(message[:48])
        bar.refresh()

    def report_log(message: str) -> None:
        bar.write(message)

    def close() -> None:
        bar.n = 100
        bar.refresh()
        bar.close()

    return report_log, report_progress, close


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    args = build_parser().parse_args(argv)
    set_language(args.lang)

    if args.gui:
        try:
            from .gui.app import main as gui_main
        except ImportError as exc:
            print(
                "Error: the graphical interface requires PyQt6. "
                "Install it with `pip install PyQt6`.",
                file=sys.stderr,
            )
            print(f"Details: {exc}", file=sys.stderr)
            return 1
        return gui_main()

    ollama = OllamaConfig(
        url=args.ollama_url,
        model=args.model,
        num_ctx=args.num_ctx,
        temperature=args.temperature,
        num_predict=args.num_predict,
        think=True if args.think else False,
    )

    if args.list_models:
        from .ollama import OllamaClient, OllamaError

        try:
            models = OllamaClient(ollama).list_models()
        except OllamaError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print("\n".join(models) if models else "No models installed in Ollama.")
        return 0

    if not args.input:
        print("Error: specify a chat file with --input (or run with --gui).", file=sys.stderr)
        return 2

    input_path = Path(args.input).expanduser()
    if not input_path.is_file():
        print(f"Error: file not found — {input_path}", file=sys.stderr)
        return 1

    if args.stats:
        return _print_stats(input_path, to_local=not args.utc)

    formats = tuple(part.strip().lower() for part in args.formats.split(",") if part.strip())
    output_path = (
        Path(args.output).expanduser()
        if args.output
        else input_path.with_name(f"{input_path.stem}_archive.pdf")
    )
    if output_path.suffix.lower() not in (".pdf", ".md"):
        output_path = output_path.with_suffix(".pdf")

    layout = LayoutOptions(
        user_name=args.user_name,
        assistant_name=args.assistant_name,
        title=args.title or input_path.stem.replace("_", " "),
        analyst_label=args.analyst or "",
        mode=args.mode,
        include_system_instruction=not args.no_system_instruction,
    )
    config = BuildConfig(
        input_path=input_path,
        output_path=output_path,
        formats=formats,
        layout=layout,
        ollama=ollama,
        finale_turns=max(0, args.finale),
        cache_path=Path(args.cache).expanduser() if args.cache else None,
        use_cache=not args.no_cache,
        to_local=not args.utc,
        language=args.lang,
    )

    report_log, report_progress, close = _make_progress(args.quiet)
    reporter = ProgressReporter(on_log=report_log, on_progress=report_progress)

    try:
        result = ChatCompressorPipeline(config, reporter).run()
    except BuildCancelled:
        print("\nBuild cancelled. Finished summaries remain in the cache.", file=sys.stderr)
        return 130
    except (ChatParseError, OSError, ValueError) as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"\nError: {exc}", file=sys.stderr)
        return 1
    finally:
        close()

    print()
    print("=" * 68)
    print("  DONE")
    print("=" * 68)
    for path in result.outputs:
        print(f"  ✓ {path}")
    print(
        f"  Turns: {result.archive.turn_count} • "
        f"time: {result.duration_seconds:.1f} s"
    )
    if result.archive_tokens:
        print(
            f"  Compression: {result.source_tokens:,} → "
            f"≈{result.archive_tokens:,} tokens "
            f"({result.compression_ratio:.1f}×)"
        )
    if result.generated_summaries or result.cached_summaries:
        print(
            f"  Summaries: {result.generated_summaries} new, "
            f"{result.cached_summaries} cached"
        )
    if result.failed_summaries:
        print(f"  Failed: {len(result.failed_summaries)} turns")
    print("=" * 68)
    return 0
