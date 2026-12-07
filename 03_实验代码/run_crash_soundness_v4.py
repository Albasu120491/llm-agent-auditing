#!/usr/bin/env python3
"""Parent/child real hard-exit runner with v4 sink provenance in both processes."""

import os
from pathlib import Path
import sys

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

from soundness_v4_collector import activate_v4

activate_v4()
import run_crash_replay as crash

# run_crash_replay launches a fresh Python for each child using its own __file__.
# Point that entrypoint at this wrapper so the child also activates v4 before
# executing any tool or crash hook. The frozen file itself is not modified.
crash.__file__ = str(Path(__file__).resolve())
crash.PROTOCOL_VERSION = os.environ.get("ALBA_SOUNDNESS_PROTOCOL", "icml_autoresearch_soundness_v4")

if __name__ == "__main__":
    raise SystemExit(crash.main())
