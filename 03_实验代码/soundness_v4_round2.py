#!/usr/bin/env python3
"""Run round-2 rolling/final with the same v4 implementation and new protocol hash."""

from pathlib import Path
import sys

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

from soundness_v4_collector import activate_v4, base

activate_v4()
base.PROTOCOL_VERSION = "icml_autoresearch_soundness_v4_round2"

if __name__ == "__main__":
    raise SystemExit(base.main())
