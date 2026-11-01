from __future__ import annotations

from chat_compressor.i18n import (
    attachment_phrase,
    get_language,
    set_language,
    t,
)


def test_switch_language():
    set_language("ru")
    assert get_language() == "ru"
    assert t("User name") == "Имя пользователя"
    set_language("en")
    assert t("User name") == "User name"


def test_missing_key_falls_back_to_english():
    set_language("ru")
    assert t("Key that does not exist") == "Key that does not exist"


def test_format_placeholders():
    set_language("ru")
    assert t("Turns: {turns}", turns=3) == "Реплик: 3"
    set_language("en")
    assert t("Turns: {turns}", turns=3) == "Turns: 3"


def test_attachment_plurals():
    set_language("en")
    assert attachment_phrase("image", 1) == "1 image"
    assert attachment_phrase("image", 2) == "2 images"

    set_language("ru")
    assert attachment_phrase("image", 1) == "1 изображение"
    assert attachment_phrase("image", 3) == "3 изображения"
    assert attachment_phrase("image", 5) == "5 изображений"


def test_unknown_language_is_ignored():
    assert set_language("de") == "en"
