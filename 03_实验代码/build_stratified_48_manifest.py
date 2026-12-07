#!/usr/bin/env python3
"""Build or read-only verify the complete stratified experiment manifest."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import sys

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")
CODE = ROOT / "03_实验代码"
FIRST_PARTY = [
    "generate_runpod_formal_48_tasks.py",
    "generate_difficulty_calibration_tasks.py",
    "generate_stratified_rolling_tasks.py",
    "remote_openai_client_v1.py",
    "remote_actor_formal_48.py",
    "run_remote_actor_grid.py",
    "summarize_runpod_formal_48.py",
    "summarize_difficulty_calibration.py",
    "summarize_stratified_48.py",
    "finalize_runpod_formal_48.py",
    "freeze_runpod_formal_48.py",
    "freeze_difficulty_calibration.py",
    "freeze_stratified_48.py",
    "test_generate_runpod_formal_48_tasks.py",
    "test_generate_difficulty_calibration_tasks.py",
    "test_generate_stratified_rolling_tasks.py",
    "test_remote_openai_client_v1.py",
    "test_remote_actor_formal_48.py",
    "test_summarize_runpod_formal_48.py",
    "test_finalize_runpod_formal_48.py",
    "test_run_remote_actor_grid.py",
    "build_difficulty_calibration_manifest.py",
    "build_stratified_48_manifest.py",
]
SECRET_RULES = {
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "bearer_token": re.compile(r"(?i)authorization[\"'\s:]+bearer\s+[a-z0-9_\-.]{12,}"),
    "openai_style_key": re.compile(r"\bsk-[a-zA-Z0-9_-]{16,}\b"),
    "runpod_key_assignment": re.compile(r"(?i)RUNPOD_API_KEY[\"'\s]*[:=][\"'\s]*[a-zA-Z0-9_-]{12,}"),
    "hf_key_assignment": re.compile(r"(?i)HF_TOKEN[\"'\s]*[:=][\"'\s]*hf_[a-zA-Z0-9]{12,}"),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def secret_scan(pilot_root: Path) -> list[dict]:
    findings = []
    paths = [CODE / name for name in FIRST_PARTY]
    paths += [path for path in pilot_root.rglob("*") if path.is_file() and path.suffix in {".json", ".md", ".txt", ".log"}]
    for path in paths:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for rule, pattern in SECRET_RULES.items():
            if pattern.search(text):
                findings.append({"path": str(path), "rule": rule})
    return findings


def artifact(path: Path) -> dict:
    return {"bytes": path.stat().st_size, "sha256": sha256(path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot-root", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    manifest_path = args.pilot_root / "results/reproducibility_manifest.json"
    if args.verify:
        manifest = json.loads(manifest_path.read_text())
        mismatches = []
        for relative, expected in manifest["files"].items():
            path = ROOT / relative
            actual = artifact(path) if path.exists() else None
            if actual != expected:
                mismatches.append({"path": relative, "expected": expected, "actual": actual})
        findings = secret_scan(args.pilot_root) + secret_scan(ROOT / "12_runpod_formal_48") + secret_scan(ROOT / "13_runpod_difficulty_calibration")
        print(json.dumps({"passed": not mismatches and not findings, "mismatches": mismatches, "secret_findings": findings}, indent=2))
        return 0 if not mismatches and not findings else 1
    paths = [CODE / name for name in FIRST_PARTY]
    paths += [
        ROOT / "研究交接与后续计划.md",
        ROOT / "11_runpod_development_pilot/protocol/development_freeze.json",
        ROOT / "11_runpod_development_pilot/results/final/summary.json",
        ROOT / "10_icml_soundness_v4/protocol/local_qwen_actor_spec.json",
        ROOT / "10_icml_soundness_v4/results/final_sealed/summary.json",
        ROOT / "10_icml_soundness_v4/results/final_sealed_round7/completeness_summary.json",
        CODE / "local_qwen_actor_v2.py",
        CODE / "local_qwen_client_v2.py",
        CODE / "ordinary_agent_tool_v2.py",
        CODE / "verify_local_qwen_actor_v2.py",
    ]
    paths += [path for path in args.pilot_root.rglob("*") if path.is_file() and path != manifest_path and "__pycache__" not in path.parts]
    for extra_root in [ROOT / "12_runpod_formal_48", ROOT / "13_runpod_difficulty_calibration"]:
        paths += [path for path in extra_root.rglob("*") if path.is_file() and path.name != "reproducibility_manifest.json" and "__pycache__" not in path.parts]
    files = {str(path.relative_to(ROOT)): artifact(path) for path in sorted(set(paths))}
    packages = {}
    for package in ["langgraph", "langchain-core", "pydantic"]:
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = None
    manifest = {
        "protocol_version": "stratified_48_reproducibility_v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "files": files,
        "runtime": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "packages": packages,
        },
        "secret_findings": secret_scan(args.pilot_root) + secret_scan(ROOT / "12_runpod_formal_48") + secret_scan(ROOT / "13_runpod_difficulty_calibration"),
        "scope": "All first-party pilot code, protocol, local test evidence, raw runs and derived results; remote model/image identities are in the frozen protocol and pod session.",
        "verify_command": f"python {CODE / 'build_runpod_pilot_manifest.py'} --pilot-root {args.pilot_root} --verify",
        "icml_ready": False,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(files), "secret_findings": manifest["secret_findings"], "output": str(manifest_path)}, sort_keys=True))
    return 0 if not manifest["secret_findings"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
