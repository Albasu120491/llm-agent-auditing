#!/usr/bin/env python3
"""Build or verify the natural-Pydantic full reproducibility and secret manifest."""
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
DEVELOPMENT = ROOT / "15_icml_completion/natural_pydantic"
MANIFEST = DEVELOPMENT / "reproducibility_manifest.json"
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


def artifact(path: Path) -> dict:
    return {"bytes": path.stat().st_size, "sha256": sha256(path)}


def secret_scan() -> list[dict]:
    findings = []
    for path in DEVELOPMENT.rglob("*"):
        if not path.is_file() or path == MANIFEST or path.suffix not in {".json", ".jsonl", ".md", ".txt", ".log", ".py", ".rb"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for rule, pattern in SECRET_RULES.items():
            if pattern.search(text):
                findings.append({"path": str(path.relative_to(ROOT)), "rule": rule})
    return findings


def paths() -> list[Path]:
    result = [path for path in DEVELOPMENT.rglob("*") if path.is_file() and path != MANIFEST and "__pycache__" not in path.parts]
    result += [
        ROOT / "15_icml_completion/pod_session_a100.json",
        ROOT / "15_icml_completion/pod_session_h100.json",
        ROOT / "11_runpod_development_pilot/results/model_artifact_manifest.json",
        ROOT / "03_实验代码/build_natural_pydantic_manifest.py",
    ]
    return sorted(set(result))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        manifest = json.loads(MANIFEST.read_text())
        mismatches = []
        for relative, expected in manifest["files"].items():
            path = ROOT / relative
            actual = artifact(path) if path.exists() else None
            if actual != expected:
                mismatches.append({"path": relative, "expected": expected, "actual": actual})
        findings = secret_scan()
        print(json.dumps({"passed": not mismatches and not findings, "mismatches": mismatches, "secret_findings": findings}, indent=2))
        return 0 if not mismatches and not findings else 1
    files = {str(path.relative_to(ROOT)): artifact(path) for path in paths()}
    packages = {}
    for package in ["pydantic-ai-slim", "langchain-core", "langgraph"]:
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = None
    manifest = {
        "protocol_version": "natural_pydantic_reproducibility_v1",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "files": files,
        "runtime": {"python": sys.version, "platform": platform.platform(), "machine": platform.machine(), "packages": packages},
        "secret_findings": secret_scan(),
        "scope": "Natural Pydantic code, fake validation, all A100/H100 raw episodes, strict independent summaries, exact-task hardware replication and pod/model identity records",
        "verify_command": "python 03_实验代码/build_natural_pydantic_manifest.py --verify",
        "production_external_validity": "open",
        "global_checker_soundness": "open",
        "icml_ready": False,
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(files), "secret_findings": manifest["secret_findings"], "output": str(MANIFEST)}, sort_keys=True))
    return 0 if not manifest["secret_findings"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
