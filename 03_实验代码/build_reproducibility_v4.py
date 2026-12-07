#!/usr/bin/env python3
"""Build the soundness-v4 reproducibility manifest with hashes and commands."""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent / "10_icml_soundness_v4"
CODE_FILES = [
    "evidence_oracle_v4.rb", "local_proof_normalizer_v4.rb", "gold_free_cascade_v4.rb",
    "evaluate_soundness_v4.rb", "soundness_v4_collector.py", "prepare_soundness_v4.py",
    "prepare_soundness_v4_round6.py", "soundness_v4_round6.py", "run_crash_soundness_v4.py",
    "minimality_soundness_v4.rb", "paired_soundness_v4.py", "summarize_soundness_v4.py",
    "freeze_soundness_v4.py", "acquire_external_v4.py", "build_external_v4_dataset.py",
    "score_external_v4.py", "verify_soundness_v4.py",
]
RESULT_FILES = [
    "protocol/round6/scenario_specs.json", "protocol/round6/splits.json", "protocol/round6/final_freeze.json",
    "results/development/summary.json", "results/rolling_validation_round6/summary.json",
    "results/final_sealed/summary.json", "results/final_sealed/paired_statistics.json",
    "results/final_sealed/replay_validation.json", "results/crash_final_sealed/replay_validation.json",
    "results/final_sealed/test_verification.json", "results/minimality_ex.json",
    "results/model_actor_status.json", "results/external/acquisition_manifest.json",
    "results/external/public_inputs.json", "results/external/gold_labels.json",
    "results/external/summary.json", "results/external/direct_summary.json",
    "results/external/label_review.json", "results/external/direct/latency.json",
    "results/delivery_verification.json", "paper/ICML_soundness_v4_实验与理论报告.md",
    "paper/theory_v4.md", "paper/近邻文献核验_2026-11-22.md", "paper/visual_acceptance.json",
    "paper/consistency_review.json",
    "paper/figures/v4_coverage_cost.png", "paper/figures/v4_minimality_substitution.png",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    files = []
    for name in CODE_FILES:
        path = CODE / name
        files.append({"path": f"03_实验代码/{name}", "role": "self_written_code", "bytes": path.stat().st_size, "sha256": sha256(path)})
    for name in RESULT_FILES:
        path = ROOT / name
        if path.exists():
            files.append({"path": f"10_icml_soundness_v4/{name}", "role": "protocol_result_or_paper", "bytes": path.stat().st_size, "sha256": sha256(path)})
    packages = {}
    for package in ["langgraph", "langchain-core", "pydantic-ai-slim"]:
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = "not_installed_in_reporting_environment"
    manifest = {
        "protocol_version": "icml_autoresearch_soundness_v4_round6",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "files": files,
        "runtime": {"python": sys.version, "ruby": subprocess.check_output(["ruby", "--version"], text=True).strip(), "packages": packages},
        "primary_results": {
            "final_summary": "results/final_sealed/summary.json",
            "final_paired_statistics": "results/final_sealed/paired_statistics.json",
            "external_summary": "results/external/summary.json",
            "delivery_verification": "results/delivery_verification.json",
        },
        "reproduction_commands": [
            "ruby 03_实验代码/test_evidence_oracle_v4.rb",
            "python -I 03_实验代码/test_soundness_v4_collector.py",
            "python -I 03_实验代码/test_soundness_v4_round6.py",
            "ruby 03_实验代码/minimality_soundness_v4.rb > results/minimality_ex.json",
            "python -I 03_实验代码/paired_soundness_v4.py",
            "python -I 03_实验代码/build_external_v4_dataset.py",
            "python -I 03_实验代码/score_external_v4.py",
            "python -I 03_实验代码/verify_soundness_v4.py"
        ],
        "third_party_policy": "Do not bulk-redistribute public trajectories in the paper package; cite official URLs, commit, S3 ETag/LastModified and SHA256 in acquisition_manifest.json",
        "submission_ready": False,
        "remaining_gates": ["two independent providers and natural framework actors", "larger public and production validation"],
    }
    output = ROOT / "results/reproducibility_manifest.json"
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "files": len(files), "submission_ready": manifest["submission_ready"]}, sort_keys=True))


if __name__ == "__main__":
    main()
