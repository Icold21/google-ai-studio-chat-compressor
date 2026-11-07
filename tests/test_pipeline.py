from __future__ import annotations

from pathlib import Path

from chat_compressor.models import LayoutOptions
from chat_compressor.pipeline import BuildConfig, ChatCompressorPipeline, ProgressReporter

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"


def test_standard_build_produces_both_formats(tmp_path):
    messages: list[str] = []
    progress: list[float] = []

    config = BuildConfig(
        input_path=FIXTURE,
        output_path=tmp_path / "archive.pdf",
        formats=("pdf", "md"),
        layout=LayoutOptions(
            user_name="Test User",
            assistant_name="Test Assistant",
            title="Test archive",
            mode="standard",
        ),
        finale_turns=1,
        use_cache=False,
        language="en",
    )
    reporter = ProgressReporter(
        on_log=messages.append,
        on_progress=lambda percent, _message: progress.append(percent),
    )
    result = ChatCompressorPipeline(config, reporter).run()

    assert len(result.outputs) == 2
    assert {path.suffix for path in result.outputs} == {".pdf", ".md"}
    assert all(path.exists() for path in result.outputs)
    assert result.archive.turn_count == 3
    assert progress[-1] == 100
    assert any("Found 3 turns" in message for message in messages)

    markdown = (tmp_path / "archive.md").read_text(encoding="utf-8")
    assert "Test archive" in markdown
    assert "[Total turns]: 3" in markdown


def test_compression_ratio_is_reported(tmp_path):
    messages: list[str] = []
    config = BuildConfig(
        input_path=FIXTURE,
        output_path=tmp_path / "archive.md",
        formats=("md",),
        layout=LayoutOptions(
            user_name="Test User",
            assistant_name="Test Assistant",
            title="Test archive",
            mode="standard",
        ),
        finale_turns=0,
        use_cache=False,
        language="en",
    )
    result = ChatCompressorPipeline(
        config, ProgressReporter(on_log=messages.append)
    ).run()

    assert result.source_tokens == result.archive.stats.total_tokens
    assert result.archive_tokens > 0
    assert result.compression_ratio > 0
    assert any("Compression" in message for message in messages)


def test_raw_build_keeps_every_response(tmp_path):
    messages: list[str] = []
    config = BuildConfig(
        input_path=FIXTURE,
        output_path=tmp_path / "archive.md",
        formats=("md",),
        layout=LayoutOptions(
            user_name="Test User",
            assistant_name="Test Assistant",
            title="Raw archive",
            mode="raw",
        ),
        finale_turns=2,
        use_cache=False,
        language="en",
    )
    result = ChatCompressorPipeline(
        config, ProgressReporter(on_log=messages.append)
    ).run()

    markdown = result.outputs[0].read_text(encoding="utf-8")
    assert "Raw archive" in markdown
    assert "Давай разберём неделю по трём блокам" in markdown
    assert "`[RESPONSE]`" not in markdown
    assert "MODEL_SELF_INSTRUCTION" not in markdown
    assert result.summaries == {}
    assert result.source_tokens == result.archive.stats.total_tokens
    assert result.archive_tokens == result.source_tokens
    assert result.compression_ratio == 1.0
    assert any("Raw mode" in message for message in messages)


def test_build_in_russian(tmp_path):
    config = BuildConfig(
        input_path=FIXTURE,
        output_path=tmp_path / "archive.md",
        formats=("md",),
        layout=LayoutOptions(
            user_name="Тестовый Пользователь",
            assistant_name="Тестовый Ассистент",
            title="Тестовый архив",
            mode="standard",
        ),
        finale_turns=0,
        use_cache=False,
        language="ru",
    )
    result = ChatCompressorPipeline(config).run()

    markdown = result.outputs[0].read_text(encoding="utf-8")
    assert "[Participants]: Тестовый Пользователь & Тестовый Ассистент" in markdown
    assert "Структура архива" in markdown
    assert "заглушка вместо многословного ответа" in markdown
