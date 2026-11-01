from __future__ import annotations

from pathlib import Path

import pytest

from chat_compressor.exporters import MarkdownExporter, PdfExporter
from chat_compressor.models import LayoutOptions
from chat_compressor.parser import load_chat

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"

SUMMARIES = {
    1: (
        "1. Thinking trajectory: аналитик фиксирует запрос и уходит от общих советов.\n"
        "2. Response summary: предложены три блока недели.\n"
        "3. Key quotes: «работа, восстановление и один свободный вечер».\n"
        "4. Model intent: дать структуру без давления."
    ),
}


@pytest.fixture()
def archive():
    return load_chat(FIXTURE)


def _layout(mode: str) -> LayoutOptions:
    return LayoutOptions(
        user_name="Тестовый Пользователь",
        assistant_name="Тестовый Ассистент",
        title="Тестовый архив",
        analyst_label="Test Model • 8k context",
        mode=mode,
    )


def test_markdown_extended(archive, tmp_path):
    main, finale = archive.split_finale(1)
    target = tmp_path / "archive.md"
    MarkdownExporter(_layout("extended")).export(
        archive, main, finale, SUMMARIES, target
    )

    text = target.read_text(encoding="utf-8")
    assert "[Participants]: Тестовый Пользователь & Тестовый Ассистент" in text
    assert "[Total turns]: 3" in text
    assert "[RESPONSE_SUMMARY • Test Model • 8k context]" in text
    assert "Thinking trajectory" in text
    assert "## [MODEL_SELF_INSTRUCTION]" in text
    assert "[/MODEL_SELF_INSTRUCTION]" in text
    assert "[THINKING]" in text


def test_markdown_standard_uses_placeholder(archive, tmp_path):
    main, finale = archive.split_finale(0)
    target = tmp_path / "archive.md"
    MarkdownExporter(_layout("standard")).export(archive, main, finale, {}, target)

    text = target.read_text(encoding="utf-8")
    assert "`[RESPONSE]`" in text
    assert "RESPONSE_SUMMARY" not in text


def test_pdf_is_created(archive, tmp_path):
    main, finale = archive.split_finale(1)
    target = tmp_path / "archive.pdf"
    PdfExporter(_layout("extended")).export(
        archive, main, finale, SUMMARIES, target
    )

    assert target.exists()
    assert target.stat().st_size > 1000
    assert target.read_bytes().startswith(b"%PDF")


def test_pdf_standard_is_created(archive, tmp_path):
    main, finale = archive.split_finale(0)
    target = tmp_path / "archive.pdf"
    PdfExporter(_layout("standard")).export(archive, main, finale, {}, target)
    assert target.exists()


def test_pdf_handles_special_characters(archive, tmp_path):
    from chat_compressor.models import Turn

    turn = Turn(
        user_text="Формула: a < b & c > d\n\n<i>не тег</i>",
        model_text="Ответ с символом & и <скобками>",
    )
    target = tmp_path / "special.pdf"
    PdfExporter(_layout("standard")).export(archive, [turn], [], {}, target)
    assert target.exists()
