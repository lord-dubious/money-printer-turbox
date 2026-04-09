#!/usr/bin/env python3
"""Compatibility wrapper for unattended YouTube operator ticks."""

import os
import sys


ROOT_DIR = "/home/violet/workspace/MoneyPrinterV2"

sys.path.insert(0, os.path.join(ROOT_DIR, "src"))
os.chdir(ROOT_DIR)
os.environ.setdefault("DISPLAY", ":99")

from src.youtube_operator import run_youtube_operator


def main() -> int:
    result = run_youtube_operator()
    status = str(result.get("status", "failed")).strip()
    if status in {"idle", "skipped"}:
        return 0
    return 0 if status != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
