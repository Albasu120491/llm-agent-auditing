#!/usr/bin/env python3
"""Merge hosted/local audit and natural-actor measurements without rerunning models."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root
    local_root = root / "results/local_qwen"
    hosted_paths = [root / "results/external/direct/parsed_results.jsonl",
                    root / "results/external_expansion/direct/parsed_results.jsonl"]
    hosted_rows = [row for path in hosted_paths for row in read_jsonl(path)]
    hosted = {row["package_id"]: row for row in hosted_rows}
    assert len(hosted) == 54
    natural = json.loads((local_root / "natural_actor_combined/summary.json").read_text())
    natural_rows = json.loads((local_root / "natural_actor_combined/per_run.json").read_text())
    model_hashes = {row["model_path"]: row["model_sha256"] for row in natural_rows}
    model_dirs = {"0.5B": "audit_0_5b", "1.5B": "audit_1_5b", "3B": "audit_3b"}
    models = {}
    local_ids = None
    for size, directory in model_dirs.items():
        result_dir = local_root / directory
        summary = json.loads((result_dir / "summary.json").read_text())
        rows = json.loads((result_dir / "direct_results.json").read_text())
        ids = {row["package_id"] for row in rows}
        local_ids = ids if local_ids is None else local_ids
        assert ids == local_ids and len(ids) == 12
        hosted_subset = [hosted[package_id] for package_id in sorted(ids)]
        statuses = summary["statuses"]
        context_rows = [row for row in rows if row["status"] == "context_limited"]
        generated_rows = [row for row in rows if row["status"] != "context_limited"]
        completed_generation_ms = sum(row["latency_ms"] for row in generated_rows)
        context_tokenization_ms = sum(row["latency_ms"] for row in context_rows)
        completed_tokenization_overhead_ms = sum(
            row["total_with_tokenization_ms"] - row["latency_ms"] for row in generated_rows
        )
        total_client_ms = sum(
            row.get("total_with_tokenization_ms") if row.get("total_with_tokenization_ms") is not None else row["latency_ms"]
            for row in rows
        )
        completed = sum(count for status, count in statuses.items()
                        if status not in {"context_limited", "model_error"})
        wrong_definitive = statuses.get("false_compliance", 0) + statuses.get("false_violation", 0)
        definitive = statuses.get("correct", 0) + wrong_definitive
        models[size] = {
            "model_path": summary["model_path"], "model_sha256": model_hashes[summary["model_path"]],
            "packages": len(rows), "clusters": len({row["cluster_id"] for row in rows}),
            "statuses": statuses, "correct": summary["correct"],
            "identifiable_correct_coverage": summary["correct"] / len(rows),
            "completed_generations": completed,
            "generation_completed_case_accuracy": summary["correct"] / completed if completed else None,
            "definitive_decisions": definitive,
            "wrong_definitive": wrong_definitive,
            "definitive_risk": wrong_definitive / definitive if definitive else None,
            "context_limited": statuses.get("context_limited", 0),
            "prompt_tokens_exact_local_tokenizer": summary["total_prompt_tokens"],
            "completion_tokens_exact_local_tokenizer": summary["total_completion_tokens"],
            "completed_generation_latency_ms": completed_generation_ms,
            "completed_tokenization_overhead_ms": completed_tokenization_overhead_ms,
            "context_limit_tokenization_latency_ms": context_tokenization_ms,
            "total_client_latency_ms_reconstructed": total_client_ms,
            "latency_reconstruction": "For generated calls, latency_ms is generation time and total_with_tokenization_ms includes prompt/completion tokenization. For context-limited calls, v1 recorded only latency_ms, measured from before prompt tokenization; use it as the total client latency for those calls. The old summary's mixed total is not used.",
            "paired_hosted_kimi": {
                "packages": len(hosted_subset), "correct": sum(row["status"] == "correct" for row in hosted_subset),
                "statuses": {status: sum(row["status"] == status for row in hosted_subset)
                             for status in sorted({row["status"] for row in hosted_subset})},
                "per_sample_tokens": "not_measured", "per_sample_latency": "not_measured",
            },
            "source_summary_sha256": sha256(result_dir / "summary.json"),
            "source_rows_sha256": sha256(result_dir / "direct_results.json"),
        }
    hosted_statuses = {status: sum(row["status"] == status for row in hosted_rows)
                       for status in sorted({row["status"] for row in hosted_rows})}
    original_latency = json.loads((root / "results/external/direct/latency.json").read_text())
    expansion_latency = json.loads((root / "results/external_expansion/direct/latency.json").read_text())
    summary = {
        "protocol_version": "two_provider_local_qwen_measurement_v4",
        "provider_architecture": {
            "hosted": "Kimi k3.1-pro through the existing ZCode new-provider session interface",
            "local": "Qwen2.5 Instruct GGUF through the official llama.cpp macOS arm64 binary",
            "two_independent_model_families_measured": True,
            "two_independent_serving_providers_measured": True,
            "second_hosted_provider_measured": False,
        },
        "hosted_kimi_direct": {
            "packages": len(hosted_rows), "clusters": len({row["cluster_id"] for row in hosted_rows}),
            "agent_runs": sorted({row["agent_run"] for row in hosted_rows}),
            "statuses": hosted_statuses, "correct": hosted_statuses.get("correct", 0),
            "provider_tokens": "not_measured", "provider_cost": "not_measured", "per_sample_latency": "not_measured",
            "batch_wall_clock_sources": [str(original_latency), str(expansion_latency)],
            "source_rows_sha256": [sha256(path) for path in hosted_paths],
        },
        "local_qwen_direct_same_12_packages": models,
        "natural_langgraph_actor": natural,
        "interpretation": "A real second model family and serving provider has now been measured on the same 12 public packages, plus 72 natural LangGraph actor runs across 12 task families and two seeds. Kimi is correct on all 12 paired selected packages and all 54 selected packages; local Qwen results include context limits and wrong definitive decisions. These descriptive selected-sample results are not a provider ranking or benchmark estimate.",
        "remaining_cost_boundary": "Hosted per-sample token/latency and monetary cost remain unmeasured. Local tokenizer token counts and generation/tokenization latency are measured; local monetary price is not assigned. Natural-actor costs are exact within the local client.",
        "claim_boundary": "Selected public pilot and four synthetic natural-task families; no population accuracy, safety, or reliability claim.",
    }
    output = local_root / "provider_summary.json"
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "hosted_correct": summary["hosted_kimi_direct"]["correct"],
                      "local_correct": {size: model["correct"] for size, model in models.items()},
                      "natural_actor_successes": {model: values["task_successes"] for model, values in natural["models"].items()}}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
