#!/usr/bin/env python3
"""Run fresh v4.1 round-7 families with the frozen v4 collector."""

from pathlib import Path
import sys

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

from soundness_v4_collector import activate_v4, base

activate_v4()
base.PROTOCOL_VERSION = "icml_autoresearch_soundness_v4_1_round7"

if __name__ == "__main__":
    raise SystemExit(base.main())
