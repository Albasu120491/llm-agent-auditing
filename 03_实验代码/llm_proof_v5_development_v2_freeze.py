#!/usr/bin/env python3
"""Create or verify the development-v2 interface-repair freeze without model calls."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT / "15_icml_completion" / "llm_proof"
OLD_FREEZE = CAMPAIGN / "protocol" / "development_freeze.json"
V1_SUMMARY = CAMPAIGN / "results" / "real_development_qwen" / "scored" / "summary.json"
FAKE_SUMMARY = CAMPAIGN / "results" / "fake_development_v2" / "qwen_valid" / "scored" / "summary.json"
DEFAULT_OUTPUT = CAMPAIGN / "protocol" / "development_v2_freeze.json"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build() -> dict:
    old = json.loads(OLD_FREEZE.read_text())
    implementation = dict(old["implementation_sha256"])
    implementation.pop("llm_proof_v5_prompts.py")
    implementation.pop("llm_proof_v5_runner.py")
    implementation.pop("llm_proof_v5_summarize.py")
    implementation.update({
        "llm_proof_v5_prompts_v2.py": sha256_file(ROOT / "03_实验代码" / "llm_proof_v5_prompts_v2.py"),
        "llm_proof_v5_runner_v2.py": sha256_file(ROOT / "03_实验代码" / "llm_proof_v5_runner_v2.py"),
        "llm_proof_v5_summarize_v2.py": sha256_file(ROOT / "03_实验代码" / "llm_proof_v5_summarize_v2.py"),
        "llm_proof_v5_development_v2_freeze.py": sha256_file(Path(__file__)),
    })
    fake = json.loads(FAKE_SUMMARY.read_text())
    local = fake["package_weighted_by_method"]["local"]
    checks = {
        "fake_evidence_class": fake["evidence_class"] == "fake_pipeline_test_no_llm_inference",
        "fake_local_extraction_failure_zero": local["extraction_failure_n"] == 0,
        "fake_cascade_reuses_local": fake["cascade_reuses_local_provider_call"] is True,
        "fake_real_model_calls_zero": fake["real_model_calls"] == 0,
    }
    if not all(checks.values()):
        raise ValueError(f"Development-v2 fake gate failed: {checks}")
    return {
        **old,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "stage": "development_v2_interface_repair",
        "prior_freeze": str(OLD_FREEZE),
        "prior_freeze_sha256": sha256_file(OLD_FREEZE),
        "implementation_sha256": implementation,
        "v1_real_development_summary": str(V1_SUMMARY),
        "v1_real_development_summary_sha256": sha256_file(V1_SUMMARY),
        "v1_negative_result": "72/72 primary-repeat local rows retained as EXTRACTION_FAILURE; v1 is not rerun or relabeled",
        "v2_method_change": "Prompt-only interface clarification: exact event_id/type/path/fields keys, path arrays, sequence mapping and minimal valid example; normalizer/oracle/cascade unchanged",
        "v2_fake_summary": str(FAKE_SUMMARY),
        "v2_fake_summary_sha256": sha256_file(FAKE_SUMMARY),
        "v2_fake_gate": checks,
        "final_sealed_unsealed": False,
        "real_model_execution_authorized": False,
        "rolling_execution_authorized": False,
        "icml_ready": False,
    }


def verify(path: Path) -> dict:
    freeze = json.loads(path.read_text())
    checks = {}
    for name, expected in freeze["implementation_sha256"].items():
        checks[f"code:{name}"] = sha256_file(ROOT / "03_实验代码" / name) == expected
    checks["prior_freeze"] = sha256_file(Path(freeze["prior_freeze"])) == freeze["prior_freeze_sha256"]
    checks["v1_summary"] = sha256_file(Path(freeze["v1_real_development_summary"])) == freeze["v1_real_development_summary_sha256"]
    checks["v2_fake_summary"] = sha256_file(Path(freeze["v2_fake_summary"])) == freeze["v2_fake_summary_sha256"]
    checks["final_sealed"] = freeze["final_sealed_unsealed"] is False
    return {"verified": all(checks.values()), "checks": checks, "freeze": str(path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        result = verify(args.output)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["verified"] else 1
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite development-v2 freeze: {args.output}")
    freeze = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(freeze, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"freeze": str(args.output), "implementation_files": len(freeze["implementation_sha256"]), "real_model_calls_by_freezer": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
