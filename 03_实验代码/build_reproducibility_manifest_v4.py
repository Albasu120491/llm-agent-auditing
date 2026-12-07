#!/usr/bin/env python3
"""Build or verify the soundness-v4 hard-gate reproducibility manifest."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def role_for(relative: str) -> str:
    if relative.startswith("03_实验代码/"):
        return "self_written_code"
    if relative.startswith("10_icml_soundness_v4/tools/"):
        return "third_party_runtime_binary"
    return "protocol_result_or_paper"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    repo = args.repo_root
    root = repo / "10_icml_soundness_v4"
    manifest_path = root / "results/reproducibility_manifest.json"
    if args.verify:
        manifest = json.loads(manifest_path.read_text())
        mismatches = []
        for item in manifest["files"]:
            path = repo / item["path"]
            if not path.exists() or path.stat().st_size != item["bytes"] or sha256(path) != item["sha256"]:
                mismatches.append(item["path"])
        model_mismatches = []
        for item in manifest["local_models"]:
            path = Path(item["path"])
            if not path.exists() or path.stat().st_size != item["bytes"] or sha256(path) != item["sha256"]:
                model_mismatches.append(item["path"])
        result = {"manifest": str(manifest_path), "files": len(manifest["files"]),
                  "file_mismatches": mismatches, "model_mismatches": model_mismatches,
                  "passed": not mismatches and not model_mismatches}
        print(json.dumps(result, sort_keys=True))
        (root / "results/manifest_verification.json").write_text(json.dumps(result, indent=2) + "\n")
        return 0 if result["passed"] else 1

    old_manifest = json.loads((root / "results/reproducibility_manifest_round6.json").read_text())
    paths = [item["path"] for item in old_manifest["files"]]
    new_paths = [
        "03_实验代码/local_proof_normalizer_v4_1.rb",
        "03_实验代码/gold_free_cascade_v4_1.rb",
        "03_实验代码/evaluate_soundness_v4_1.rb",
        "03_实验代码/test_normalizer_v4_1.rb",
        "03_实验代码/local_qwen_client.py",
        "03_实验代码/audit_local_qwen.py",
        "03_实验代码/local_qwen_client_v2.py",
        "03_实验代码/local_qwen_actor_v2.py",
        "03_实验代码/ordinary_agent_tool_v2.py",
        "03_实验代码/test_local_qwen_client_v2.py",
        "03_实验代码/test_ordinary_agent_tool_v2.py",
        "03_实验代码/verify_local_qwen_actor_v2.py",
        "03_实验代码/combine_natural_actor_v2.py",
        "03_实验代码/expand_external_v4.py",
        "03_实验代码/build_external_expansion_dataset.py",
        "03_实验代码/measure_external_missingness_v4.py",
        "03_实验代码/summarize_local_provider_v4.py",
        "03_实验代码/measure_cascade_cost_v4_1.rb",
        "03_实验代码/build_hard_gate_summary_v4.py",
        "03_实验代码/verify_hard_gate_delivery_v4.py",
        "03_实验代码/build_reproducibility_manifest_v4.py",
        "10_icml_soundness_v4/campaign_protocol.md",
        "10_icml_soundness_v4/protocol/round7/scenario_specs.json",
        "10_icml_soundness_v4/protocol/round7/splits.json",
        "10_icml_soundness_v4/protocol/round7/final_freeze.json",
        "10_icml_soundness_v4/protocol/local_qwen_actor_spec.json",
        "10_icml_soundness_v4/protocol/local_qwen_actor_rolling_spec.json",
        "10_icml_soundness_v4/protocol/local_qwen_actor_rolling_freeze.json",
        "10_icml_soundness_v4/results/final_sealed_round7/summary.json",
        "10_icml_soundness_v4/results/final_sealed_round7/completeness_summary.json",
        "10_icml_soundness_v4/results/local_qwen/audit_0_5b/summary.json",
        "10_icml_soundness_v4/results/local_qwen/audit_0_5b/direct_results.json",
        "10_icml_soundness_v4/results/local_qwen/audit_1_5b/summary.json",
        "10_icml_soundness_v4/results/local_qwen/audit_1_5b/direct_results.json",
        "10_icml_soundness_v4/results/local_qwen/audit_3b/summary.json",
        "10_icml_soundness_v4/results/local_qwen/audit_3b/direct_results.json",
        "10_icml_soundness_v4/results/local_qwen/natural_actor_v2_2/summary.json",
        "10_icml_soundness_v4/results/local_qwen/natural_actor_v2_2_rolling/summary.json",
        "10_icml_soundness_v4/results/local_qwen/natural_actor_combined/summary.json",
        "10_icml_soundness_v4/results/local_qwen/natural_actor_combined/per_run.json",
        "10_icml_soundness_v4/results/local_qwen/provider_summary.json",
        "10_icml_soundness_v4/results/external_expansion/public_inputs.json",
        "10_icml_soundness_v4/results/external_expansion/gold_labels.json",
        "10_icml_soundness_v4/results/external_expansion/summary.json",
        "10_icml_soundness_v4/results/external_expansion/acquisition_manifest.json",
        "10_icml_soundness_v4/results/external_expansion/acquisition_manifest_round2.json",
        "10_icml_soundness_v4/results/external_expansion/label_review.json",
        "10_icml_soundness_v4/results/external_missingness/summary.json",
        "10_icml_soundness_v4/results/external_missingness/native_public_measurements.json",
        "10_icml_soundness_v4/results/external_missingness/semantic_gold_join.json",
        "10_icml_soundness_v4/results/cascade_cost_round7/summary.json",
        "10_icml_soundness_v4/results/cascade_cost_round7/per_package.json",
        "10_icml_soundness_v4/results/literature_review_2026-11-23.json",
        "10_icml_soundness_v4/results/hard_gate_summary.json",
        "10_icml_soundness_v4/results/delivery_verification.json",
        "10_icml_soundness_v4/results/model_actor_status.json",
        "10_icml_soundness_v4/results/reproducibility_manifest_round6.json",
        "10_icml_soundness_v4/results/delivery_verification_round6.json",
        "10_icml_soundness_v4/results/model_actor_status_round6.json",
        "10_icml_soundness_v4/当前研究结论.md",
        "10_icml_soundness_v4/天亮结果.md",
        "10_icml_soundness_v4/negative_results.md",
        "10_icml_soundness_v4/iteration_log.md",
        "10_icml_soundness_v4/experiment_registry.json",
        "10_icml_soundness_v4/paper/ICML_硬门槛扩展_2026-11-23.md",
        "10_icml_soundness_v4/paper/近邻文献复核_2026-11-23.md",
        "10_icml_soundness_v4/paper/consistency_review_2026-11-23.json",
        "10_icml_soundness_v4/tools/llama-b12632/llama-b12632-bin-macos-arm64.tar.gz",
        "09_icml_autoresearch/天亮结果.md",
        "研究交接与后续计划.md",
    ]
    paths = sorted(set(paths + new_paths))
    missing = [relative for relative in paths if not (repo / relative).is_file()]
    if missing:
        raise FileNotFoundError(json.dumps(missing, ensure_ascii=False))
    files = [{"path": relative, "role": role_for(relative), "bytes": (repo / relative).stat().st_size,
              "sha256": sha256(repo / relative)} for relative in paths]

    provider = json.loads((root / "results/local_qwen/provider_summary.json").read_text())
    models = []
    for size, item in provider["local_qwen_direct_same_12_packages"].items():
        path = Path(item["model_path"])
        models.append({"size": size, "path": str(path), "bytes": path.stat().st_size,
                       "sha256": item["model_sha256"], "hash_source": "Natural actor run manifests; independently recomputed in --verify mode"})
    archive = root / "tools/llama-b12632/llama-b12632-bin-macos-arm64.tar.gz"
    cli = root / "tools/llama-b12632/llama-b12632/llama-cli"
    tokenizer = root / "tools/llama-b12632/llama-b12632/llama-tokenize"
    manifest = {
        "protocol_version": "icml_autoresearch_soundness_v4_hard_gate_reproducibility_v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "files": files,
        "file_count": len(files),
        "primary_results": {
            "hard_gate_summary": "results/hard_gate_summary.json",
            "delivery_verification": "results/delivery_verification.json",
            "independent_consistency_review": "paper/consistency_review_2026-11-23.json",
            "provider_summary": "results/local_qwen/provider_summary.json",
            "natural_actor_72": "results/local_qwen/natural_actor_combined/summary.json",
            "external_54": "results/external_expansion/summary.json",
            "real_missingness": "results/external_missingness/summary.json",
            "cascade_cost": "results/cascade_cost_round7/summary.json",
            "round6_final": "results/final_sealed/summary.json",
            "round7_completeness": "results/final_sealed_round7/completeness_summary.json",
            "literature_review": "paper/近邻文献复核_2026-11-23.md",
        },
        "local_models": models,
        "llama_cpp": {
            "build": "b12632-8cb0d98cc",
            "official_asset_api": "https://api.github.com/repos/ggml-org/llama.cpp/releases/assets/779359070",
            "archive": str(archive), "archive_bytes": archive.stat().st_size, "archive_sha256": sha256(archive),
            "llama_cli_sha256": sha256(cli), "llama_tokenize_sha256": sha256(tokenizer),
        },
        "runtime": {
            "python": sys.version, "python_executable": sys.executable,
            "ruby": subprocess.run(["/usr/bin/ruby", "-v"], capture_output=True, text=True).stdout.strip(),
            "platform": platform.platform(), "machine": platform.machine(),
            "packages": old_manifest["runtime"]["packages"],
        },
        "reproduction_commands": [
            "/usr/bin/ruby 03_实验代码/test_evidence_oracle_v4.rb",
            "/usr/bin/ruby 03_实验代码/test_normalizer_v4_1.rb",
            "python 03_实验代码/test_soundness_v4_collector.py",
            "python 03_实验代码/test_local_qwen_client_v2.py",
            "python 03_实验代码/test_ordinary_agent_tool_v2.py",
            "python -I 03_实验代码/measure_external_missingness_v4.py --root 10_icml_soundness_v4 --output 10_icml_soundness_v4/results/external_missingness",
            "python 03_实验代码/verify_local_qwen_actor_v2.py --run-root 10_icml_soundness_v4/runs/local_qwen_natural_v2_2_rolling --spec 10_icml_soundness_v4/protocol/local_qwen_actor_rolling_spec.json --output 10_icml_soundness_v4/results/local_qwen/natural_actor_v2_2_rolling --expected-runs 48 --expected-models 3",
            "python 03_实验代码/combine_natural_actor_v2.py --development 10_icml_soundness_v4/results/local_qwen/natural_actor_v2_2 --rolling 10_icml_soundness_v4/results/local_qwen/natural_actor_v2_2_rolling --output 10_icml_soundness_v4/results/local_qwen/natural_actor_combined",
            "python -I 03_实验代码/summarize_local_provider_v4.py --root 10_icml_soundness_v4",
            "/usr/bin/ruby 03_实验代码/measure_cascade_cost_v4_1.rb FROZEN_ROUND7_PUBLIC_INPUT 10_icml_soundness_v4/results/final_sealed_round7/evaluation 10_icml_soundness_v4/results/cascade_cost_round7",
            "python -I 03_实验代码/build_hard_gate_summary_v4.py --root 10_icml_soundness_v4",
            "python -I 03_实验代码/verify_hard_gate_delivery_v4.py --root 10_icml_soundness_v4",
            "python -I 03_实验代码/build_reproducibility_manifest_v4.py --repo-root . --verify",
        ],
        "do_not_rerun": [
            "09_icml_autoresearch final sets",
            "10_icml_soundness_v4 round6 and round7 final worlds",
            "54-sample external model audits",
            "72 natural actor trajectories",
        ],
        "negative_result_artifacts": [
            "results/external_missingness_v1_invalid_denominator",
            "results/cascade_cost_round7_v1_case_sensitive_invalid",
            "results/local_qwen/provider_summary_v1_invalid_risk_denominator.json",
            "results/local_qwen/provider_summary_v3_mixed_latency_invalid.json",
            "results/hard_gate_summary_v2_mixed_latency_invalid.json",
            "runs/local_qwen_natural",
            "runs/local_qwen_natural_v2",
            "runs/local_qwen_natural_v2_1",
        ],
        "remaining_gates": [
            "finite and global checker completeness beyond identity-spec adapters",
            "population-level public/production external validity",
            "natural Pydantic actor",
            "hosted per-sample tokens, latency and monetary cost",
        ],
        "submission_ready": False,
        "third_party_policy": old_manifest["third_party_policy"],
        "claim_boundary": "Hashes and commands reproduce analyses and integrity checks, not acceptance or global soundness. Old final files are inputs, not targets for repair or rerunning.",
    }
    manifest["reproduction_commands"] = [
        command.replace("python ", f"{sys.executable} ", 1) if command.startswith("python ") else command
        for command in manifest["reproduction_commands"]
    ]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"manifest": str(manifest_path), "files": len(files), "models": len(models)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
