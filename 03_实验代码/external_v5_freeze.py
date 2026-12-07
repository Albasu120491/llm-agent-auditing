#!/usr/bin/env python3
"""Generate or verify a development-only freeze; never authorise acquisition."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import platform
import re
import sys
from typing import Any

from external_v5_registry import PROTOCOL_VERSION, SOURCE_COMMIT, canonical_json

SECRET_RULES = {
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "bearer": re.compile(r"(?i)authorization[\"'\s:]+bearer\s+[a-z0-9_.-]{12,}"),
    "openai_key": re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    "runpod_assignment": re.compile(r"(?i)RUNPOD_API_KEY[\"'\s]*[:=][\"'\s]*[A-Za-z0-9_-]{12,}"),
}
LEGACY_SOURCES = (
    "10_icml_soundness_v4/results/external/public_inputs.json",
    "10_icml_soundness_v4/results/external_expansion/public_inputs.json",
    "09_icml_autoresearch/results/swebench_vt/manifest.json",
    "09_icml_autoresearch/downloads/swe-bench-verified-mini/source_s3_trajs_listing.xml",
)


def file_record(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def secret_findings(paths: list[Path]) -> list[dict[str, str]]:
    findings = []
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        for name, pattern in SECRET_RULES.items():
            if pattern.search(text):
                findings.append({"path": str(path), "rule": name})
    return findings


def freeze_paths(project_root: Path, external_root: Path) -> tuple[list[Path], list[Path]]:
    code = sorted((project_root / "03_实验代码").glob("external_v5_*.py"))
    external = [external_root / "analysis_plan.md", external_root / "negative_results.md"]
    external += sorted((external_root / "protocol").glob("*.json"))
    external += sorted((external_root / "fixtures").glob("*.json"))
    freeze_path = external_root / "protocol/development_freeze.json"
    external = [path for path in external if path.exists() and path != freeze_path]
    legacy = [project_root / relative for relative in LEGACY_SOURCES]
    return code + external, legacy


def build_freeze(project_root: Path, external_root: Path) -> dict[str, Any]:
    paths, legacy = freeze_paths(project_root, external_root)
    if not (external_root / "analysis_plan.md").exists() or not (external_root / "negative_results.md").exists():
        raise FileNotFoundError("analysis_plan.md and negative_results.md must exist before freezing")
    files = {str(path.relative_to(project_root)): file_record(path) for path in paths}
    legacy_files = {
        str(path.relative_to(project_root)): file_record(path) if path.exists() else None
        for path in legacy
    }
    secrets = secret_findings(paths)
    if secrets:
        raise ValueError(f"Secret scan failed: {secrets}")
    created_at = dt.datetime.now(dt.timezone.utc).isoformat()
    return {
        "protocol_version": PROTOCOL_VERSION,
        "freeze_kind": "DEVELOPMENT_FIXTURE_ONLY_NOT_SCIENTIFIC_EXECUTION_AUTHORISATION",
        "created_at": created_at,
        "source_commit": SOURCE_COMMIT,
        "files": files,
        "protocol_files_sha256": hashlib.sha256(canonical_json(files).encode("utf-8")).hexdigest(),
        "legacy_source_files_read_only": legacy_files,
        "secret_findings": secrets,
        "runtime": {"python": sys.version, "platform": platform.platform(), "machine": platform.machine()},
        "test_command": "python3 -I -m unittest discover -s 03_实验代码 -p 'external_v5_test_*.py' -v",
        "permissions": {
            "cloud_resource_creation": False, "model_calls": False,
            "network_downloads": False, "future_runpod_adapter_requires_separate_authorisation": True,
        },
        "sample_contract": {
            "official_runs": 6, "cached_official_frame_instances": 500,
            "prospective_eligible_instances_after_legacy_exclusions": 477,
            "new_instances": 80, "package_slots": 240,
            "glm_subset": 60, "exclude_legacy_54_and_09": True,
            "complete_four_assets_required": False, "size_filter_8MiB": False,
        },
        "icml_ready": False,
    }


def verify_freeze(project_root: Path, external_root: Path) -> dict[str, Any]:
    path = external_root / "protocol/development_freeze.json"
    freeze = json.loads(path.read_text(encoding="utf-8"))
    mismatches = []
    for section in ("files", "legacy_source_files_read_only"):
        for relative, expected in freeze[section].items():
            target = project_root / relative
            actual = file_record(target) if target.exists() else None
            if actual != expected:
                mismatches.append({"path": relative, "section": section,
                                   "expected": expected, "actual": actual})
    current_paths, _ = freeze_paths(project_root, external_root)
    frozen_paths = {project_root / relative for relative in freeze["files"]}
    added = sorted(str(path.relative_to(project_root)) for path in set(current_paths) - frozen_paths)
    removed = sorted(str(path.relative_to(project_root)) for path in frozen_paths - set(current_paths))
    secrets = secret_findings(current_paths)
    passed = not mismatches and not added and not removed and not secrets
    return {"passed": passed, "mismatches": mismatches, "added_files": added,
            "removed_files": removed, "secret_findings": secrets,
            "development_fixture_only": True, "icml_ready": False}


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--external-root", type=Path, default=project_root / "15_icml_completion/external")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        result = verify_freeze(project_root, args.external_root)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if result["passed"] else 1
    freeze = build_freeze(project_root, args.external_root)
    output = args.external_root / "protocol/development_freeze.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(freeze, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "files": len(freeze["files"]),
                      "development_only": True, "cloud_or_model_execution": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
