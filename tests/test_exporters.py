from __future__ import annotations

from pathlib import Path

import pytest

from chat_compressor.exporters import MarkdownExporter, PdfExporter
from chat_compressor.i18n import set_language
from chat_compressor.models import LayoutOptions
from chat_compressor.parser import load_chat

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"

SUMMARIES = {
    1: (
        "1. Thinking trajectory: the analyst records the request and avoids generic advice.\n"
        "2. Response summary: three blocks of the week were proposed.\n"
        "3. Key quotes: “work, recovery and one free evening”.\n"
        "4. Model intent: give structure without pressure."
    ),
}


@pytest.fixture()
def archive():
    return load_chat(FIXTURE)


def _layout(mode: str) -> LayoutOptions:
    return LayoutOptions(
        user_name="Test User",
        assistant_name="Test Assistant",
        title="Test archive",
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
    assert "[Participants]: Test User & Test Assistant" in text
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


def test_markdown_render_matches_export(archive, tmp_path):
    main, finale = archive.split_finale(0)
    exporter = MarkdownExporter(_layout("standard"))
    text = exporter.render(archive, main, finale, {})

    target = tmp_path / "archive.md"
    exporter.export(archive, main, finale, {}, target)

    assert text == target.read_text(encoding="utf-8")
    assert "Test archive" in text


def test_markdown_includes_system_instruction(archive, tmp_path):
    main, finale = archive.split_finale(0)
    target = tmp_path / "archive.md"
    MarkdownExporter(_layout("raw")).export(archive, main, finale, {}, target)

    text = target.read_text(encoding="utf-8")
    assert "## [SYSTEM_INSTRUCTION]" in text
    assert "Ты — спокойный и внимательный собеседник." in text


def test_markdown_can_omit_system_instruction(archive, tmp_path):
    layout = _layout("raw")
    layout.include_system_instruction = False
    target = tmp_path / "archive.md"
    MarkdownExporter(layout).export(archive, archive.turns, [], {}, target)

    text = target.read_text(encoding="utf-8")
    assert "SYSTEM_INSTRUCTION" not in text
    assert "спокойный и внимательный" not in text


def test_markdown_raw_keeps_the_full_dialogue(archive, tmp_path):
    target = tmp_path / "archive.md"
    MarkdownExporter(_layout("raw")).export(archive, archive.turns, [], {}, target)

    text = target.read_text(encoding="utf-8")
    assert "Давай разберём неделю по трём блокам" in text
    assert "Документ небольшой" in text
    assert "Нужно уточнить контекст" in text
    assert "`[RESPONSE]`" not in text
    assert "RESPONSE_SUMMARY" not in text
    assert "MODEL_SELF_INSTRUCTION" not in text
    assert "<details><summary>Thinking</summary>" in text


def test_markdown_russian_labels(archive, tmp_path):
    set_language("ru")
    main, finale = archive.split_finale(0)
    target = tmp_path / "archive.md"
    MarkdownExporter(_layout("standard")).export(archive, main, finale, {}, target)

    text = target.read_text(encoding="utf-8")
    assert "Структура архива" in text
    assert "_(сообщение без текста / медиавложение)_" in text


def test_pdf_is_created(archive, tmp_path):
    main, finale = archive.split_finale(1)
    target = tmp_path / "archive.pdf"
    PdfExporter(_layout("extended")).export(
        archive, main, finale, SUMMARIES, target
    )

    assert target.exists()
    assert target.stat().st_size > 1000
    assert target.read_bytes().startswith(b"%PDF")


def test_pdf_raw_is_created(archive, tmp_path):
    target = tmp_path / "archive.pdf"
    PdfExporter(_layout("raw")).export(archive, archive.turns, [], {}, target)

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
        user_text="Formula: a < b & c > d\n\n<i>not a tag</i>",
        model_text="A response with & and <brackets>",
    )
    target = tmp_path / "special.pdf"
    PdfExporter(_layout("standard")).export(archive, [turn], [], {}, target)
    assert target.exists()
