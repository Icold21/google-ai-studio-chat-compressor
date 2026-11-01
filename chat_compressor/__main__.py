"""Run with ``python -m chat_compressor``."""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    # Without arguments it is more convenient to open the GUI.
    arguments = sys.argv[1:] or ["--gui"]
    raise SystemExit(main(arguments))
