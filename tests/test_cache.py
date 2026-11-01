from __future__ import annotations

import json

from chat_compressor.cache import SummaryCache, fingerprint


def test_roundtrip(tmp_path):
    path = tmp_path / "cache.json"
    cache = SummaryCache(path)
    cache.set_meta(model="test", prompt_version=2)
    cache.put(1, "summary one", "hash-a")
    cache.save()

    loaded = SummaryCache(path).load()
    assert loaded.get(1, "hash-a") == "summary one"
    assert loaded.get(1, "hash-b") is None
    assert loaded.get(2) is None
    assert len(loaded) == 1


def test_errors_are_not_used(tmp_path):
    path = tmp_path / "cache.json"
    cache = SummaryCache(path)
    cache.put(1, "(Ошибка генерации: timeout)")
    cache.save()

    loaded = SummaryCache(path).load()
    assert loaded.get(1) is None


def test_legacy_flat_cache(tmp_path):
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps({"1": "old summary"}), encoding="utf-8")

    cache = SummaryCache(path).load()
    assert cache.is_legacy
    assert cache.get(1) == "old summary"


def test_prune(tmp_path):
    cache = SummaryCache(tmp_path / "cache.json")
    for index in range(1, 6):
        cache.put(index, f"summary {index}")
    cache.prune(3)
    assert cache.get(3) == "summary 3"
    assert cache.get(4) is None


def test_fingerprint_depends_on_content():
    assert fingerprint("a", "b") != fingerprint("a", "c")
    assert fingerprint("a", "b") == fingerprint("a", "b")
