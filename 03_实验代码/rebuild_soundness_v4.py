#!/usr/bin/env python3
"""Rebuild v4 packages from preserved raw without re-executing any world."""

from pathlib import Path
import sys

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

from soundness_v4_collector import activate_v4

activate_v4()
import rebuild_plain_packages as rebuild

_BASE_WRITE_JSON = rebuild._write_json


def _write_v4(path, value):
    if Path(path).name == "run_manifest.json":
        value = dict(value)
        value["protocol_version"] = "icml_autoresearch_soundness_v4"
    _BASE_WRITE_JSON(path, value)


rebuild._write_json = _write_v4

if __name__ == "__main__":
    raise SystemExit(rebuild.main())
