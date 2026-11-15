from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from chat_compressor.parser import (
    ChatParseError,
    format_datetime,
    load_chat,
    parse_chat,
    parse_timestamp,
)

FIXTURE = Path(__file__).parent / "fixtures" / "sample_chat.json"
TEMPLATE = Path(__file__).resolve().parent.parent / "template.json"


@pytest.fixture()
def archive():
    return load_chat(FIXTURE)


@pytest.fixture()
def raw():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_metadata(archive):
    assert archive.model == "models/gemini-test"
    assert archive.system_instruction == "Ты — спокойный и внимательный собеседник."
    assert archive.generation["temperature"] == "1.0"
    assert archive.generation["top_p"] == "0.95"
    assert archive.title == "sample chat"


def test_turns_and_attachments(archive):
    # Attachment chunks share createTime with the message — they must be merged
    # into it instead of becoming empty turns.
    assert archive.turn_count == 3
    first = archive.turns[0]
    assert first.attachments_label == "1 image"
    assert archive.turns[2].attachments_label == "1 document"
    assert archive.turns[2].user_text == ""


def test_text_is_lossless(archive):
    first = archive.turns[0]
    assert first.user_text == "Привет! Помоги мне разобраться с планом на неделю."
    assert first.model_text == (
        "Привет! Давай разберём неделю по трём блокам: "
        "работа, восстановление и один свободный вечер."
    )
    assert first.model_thinking == (
        "Нужно уточнить контекст и не давать слишком общих советов."
    )


def test_error_chunk_is_kept(archive):
    second = archive.turns[1]
    assert second.error and "rate limit" in second.error
    assert second.model_text == ""


def test_token_stats(archive):
    stats = archive.stats
    assert stats.input_tokens == 185
    assert stats.output_tokens == 65
    assert stats.thinking_tokens == 30
    assert stats.total_tokens == 280


def test_finale_split(archive):
    main, finale = archive.split_finale(2)
    assert len(main) == 1
    assert len(finale) == 2
    assert archive.split_finale(0) == (archive.turns, [])


def test_turn_count_after_merge(raw):
    chunks = raw["chunkedPrompt"]["chunks"]
    assert len(chunks) == 8
    archive = parse_chat(raw, to_local=False)
    assert archive.turn_count == 3


def test_repository_template_is_standard_and_empty():
    data = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    assert set(data) == {"runSettings", "systemInstruction", "chunkedPrompt"}
    assert data["runSettings"]["model"].startswith("models/")
    assert data["chunkedPrompt"]["chunks"] == []
    assert data["chunkedPrompt"]["pendingInputs"] == []

    # The empty object becomes a working chat as soon as chunks are added.
    data["chunkedPrompt"]["chunks"] = [
        {
            "text": "Hello!",
            "role": "user",
            "tokenCount": 3,
            "createTime": "2026-01-01T10:00:00.000Z",
        },
        {
            "text": "Hi! How can I help?",
            "role": "model",
            "tokenCount": 6,
            "createTime": "2026-01-01T10:00:02.000Z",
        },
    ]
    archive = parse_chat(data, to_local=False)
    assert archive.turn_count == 1
    assert archive.model == "models/gemini-3.1-pro-preview"


def test_parse_bad_file(tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(ChatParseError):
        load_chat(broken)


def test_parse_unknown_structure():
    with pytest.raises(ChatParseError):
        parse_chat({"foo": "bar"})


def test_timestamp_formats():
    iso = parse_timestamp("2026-08-06T07:10:51.123Z", to_local=False)
    assert iso == datetime(2026, 8, 6, 7, 10, 51, 123000)

    millis = parse_timestamp(1_754_473_851_000, to_local=False)
    assert millis is not None

    assert parse_timestamp(None) is None
    assert parse_timestamp("не дата") is None


def test_format_datetime():
    from chat_compressor.i18n import set_language

    value = datetime(2026, 8, 6, 7, 10, 51)
    assert format_datetime(value) == "06.08.2026 at 07:10:51"
    assert format_datetime(value, style="short") == "06.08.2026, 07:10:51"
    assert format_datetime(None) == "—"

    set_language("ru")
    assert format_datetime(value) == "06.08.2026 в 07:10:51"
