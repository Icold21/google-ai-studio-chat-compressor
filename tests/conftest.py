from __future__ import annotations

import pytest

from chat_compressor.i18n import set_language


@pytest.fixture(autouse=True)
def reset_language():
    """Keep the global language stable across tests."""
    set_language("en")
    yield
    set_language("en")
