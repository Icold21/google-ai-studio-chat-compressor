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
            user_name="Тестовый Пользователь",
            assistant_name="Тестовый Ассистент",
            title="Тестовый архив",
            mode="standard",
        ),
        finale_turns=1,
        use_cache=False,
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
    assert any("Найдено реплик" in message for message in messages)

    markdown = (tmp_path / "archive.md").read_text(encoding="utf-8")
    assert "Тестовый архив" in markdown
    assert "[Total turns]: 3" in markdown
