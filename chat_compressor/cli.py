"""Интерфейс командной строки."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .errors import BuildCancelled
from .models import LayoutOptions, OllamaConfig
from .parser import ChatParseError, format_datetime
from .pipeline import BuildConfig, ChatCompressorPipeline, ProgressReporter, probe_chat


def _configure_console() -> None:
    """На Windows консоль может быть в cp1251 — переключаем на UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chat-compressor",
        description=(
            "Сжимает длинный чат Google AI Studio в PDF или Markdown. "
            "Стандартный режим заменяет ответы заглушками, расширенный — "
            "строит мета-саммари локальной моделью через Ollama."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=__version__)

    source = parser.add_argument_group("источник и результат")
    source.add_argument("-i", "--input", required=False, help="JSON-файл чата из Google AI Studio")
    source.add_argument("-o", "--output", help="Базовый путь результата (по умолчанию <чат>_archive.pdf)")
    source.add_argument(
        "--formats",
        default="pdf",
        help="Форматы через запятую: pdf, md",
    )
    source.add_argument("--finale", type=int, default=2, help="Сколько последних реплик вынести в финал")
    source.add_argument("--cache", help="Путь к кэшу саммари")
    source.add_argument("--no-cache", action="store_true", help="Не читать и не писать кэш")

    mode = parser.add_argument_group("режим")
    mode.add_argument("--mode", choices=("standard", "extended"), default="standard")
    mode.add_argument("--ollama-url", default="http://localhost:11434")
    mode.add_argument("--model", default="qwen3.5:4b", help="Модель Ollama для расширенного режима")
    mode.add_argument("--num-ctx", type=int, default=8192, help="Размер контекста модели")
    mode.add_argument("--temperature", type=float, default=0.2)
    mode.add_argument("--num-predict", type=int, default=600, help="Лимит токенов ответа аналитика")
    mode.add_argument(
        "--think",
        action="store_true",
        help="Разрешить модели рассуждать перед ответом (по умолчанию thinking выключен)",
    )

    archive = parser.add_argument_group("оформление архива")
    archive.add_argument("--user-name", default="Пользователь")
    archive.add_argument("--assistant-name", default="Ассистент")
    archive.add_argument("--title", help="Заголовок архива (по умолчанию — имя файла чата)")
    archive.add_argument("--analyst", help="Подпись аналитика (по умолчанию — модель и контекст)")

    extra = parser.add_argument_group("дополнительно")
    extra.add_argument("--stats", action="store_true", help="Только показать статистику файла")
    extra.add_argument("--list-models", action="store_true", help="Показать модели, установленные в Ollama")
    extra.add_argument("--quiet", action="store_true", help="Не печатать журнал сборки")
    extra.add_argument(
        "--utc",
        action="store_true",
        help="Показывать время в UTC, а не в локальном часовом поясе",
    )
    extra.add_argument("--gui", action="store_true", help="Открыть графический интерфейс")
    return parser


def _print_stats(path: Path, *, to_local: bool = True) -> int:
    try:
        archive = probe_chat(path, to_local=to_local)
    except ChatParseError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    stats = archive.stats
    print("═" * 68)
    print("  СТАТИСТИКА ЧАТА")
    print("═" * 68)
    print(f"  Файл          : {path}")
    print(f"  Размер        : {archive.source_size / 1024 / 1024:.2f} МБ")
    print(f"  Модель        : {archive.model}")
    print(f"  Реплик        : {archive.turn_count}")
    print(f"  Первое сообщение: {format_datetime(archive.start_time)}")
    print(f"  Последнее     : {format_datetime(archive.end_time)}")
    print("─" * 68)
    print(f"  Input tokens  : {stats.input_tokens:,}")
    print(f"  Output tokens : {stats.output_tokens:,}")
    if stats.thinking_tokens:
        print(f"  Thinking      : {stats.thinking_tokens:,}")
    print(f"  Total tokens  : {stats.total_tokens:,}")
    if archive.system_instruction:
        print(f"  Системная инструкция: {len(archive.system_instruction)} символов")
    print("═" * 68)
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
        desc="Сборка",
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

    if args.gui:
        try:
            from .gui.app import main as gui_main
        except ImportError as exc:
            print(
                "Ошибка: для графического интерфейса нужен PyQt6. "
                "Установите его командой `pip install PyQt6`.",
                file=sys.stderr,
            )
            print(f"Подробности: {exc}", file=sys.stderr)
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
            print(f"Ошибка: {exc}", file=sys.stderr)
            return 1
        print("\n".join(models) if models else "В Ollama нет установленных моделей.")
        return 0

    if not args.input:
        print("Ошибка: укажите файл чата через --input (или запустите с --gui).", file=sys.stderr)
        return 2

    input_path = Path(args.input).expanduser()
    if not input_path.is_file():
        print(f"Ошибка: файл не найден — {input_path}", file=sys.stderr)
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
    )

    report_log, report_progress, close = _make_progress(args.quiet)
    reporter = ProgressReporter(on_log=report_log, on_progress=report_progress)

    try:
        result = ChatCompressorPipeline(config, reporter).run()
    except BuildCancelled:
        print("\nСборка отменена. Готовые саммари остались в кэше.", file=sys.stderr)
        return 130
    except (ChatParseError, OSError, ValueError) as exc:
        print(f"\nОшибка: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"\nОшибка: {exc}", file=sys.stderr)
        return 1
    finally:
        close()

    print()
    print("═" * 68)
    print("  ГОТОВО")
    print("═" * 68)
    for path in result.outputs:
        print(f"  ✓ {path}")
    print(f"  Реплик: {result.archive.turn_count} • время: {result.duration_seconds:.1f} с")
    if result.generated_summaries or result.cached_summaries:
        print(
            f"  Саммари: {result.generated_summaries} новых, "
            f"{result.cached_summaries} из кэша"
        )
    if result.failed_summaries:
        print(f"  Не удалось: {len(result.failed_summaries)} реплик")
    print("═" * 68)
    return 0

