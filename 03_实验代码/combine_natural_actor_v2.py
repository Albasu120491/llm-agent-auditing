#!/usr/bin/env python3
"""Combine development and rolling natural actor audits with family clustering."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import sys

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))
from verify_local_qwen_actor_v2 import aggregate


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clustered_success(rows: list[dict], families: list[str], model_path: str) -> list[float]:
    return [sum(row["task_success"] for row in rows if row["model_path"] == model_path and row["family_id"] == family) /
            sum(row["model_path"] == model_path and row["family_id"] == family for row in rows)
            for family in families]


def bootstrap_interval(values: list[float], rng: random.Random, replicates: int = 2000) -> list[float]:
    estimates = []
    for _ in range(replicates):
        estimates.append(sum(rng.choice(values) for _ in values) / len(values))
    estimates.sort()
    return [estimates[int(0.025 * (replicates - 1))], estimates[int(0.975 * (replicates - 1))]]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--rolling", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    development = json.loads((args.development / "per_run.json").read_text())
    rolling = json.loads((args.rolling / "per_run.json").read_text())
    rows = development + rolling
    keys = [(row["model_path"], row["task_id"]) for row in rows]
    assert len(keys) == len(set(keys)) == 72
    models = sorted({row["model_path"] for row in rows})
    families = sorted({row["family_id"] for row in rows})
    assert len(models) == 3 and len(families) == 12
    assert all(sum(row["model_path"] == model for row in rows) == 24 for model in models)
    assert all(sum(row["family_id"] == family for row in rows) == 6 for family in families)
    rng = random.Random(20261123)
    model_summary = {}
    for model in models:
        overall = aggregate(rows, model)
        values = clustered_success(rows, families, model)
        overall["family_cluster_bootstrap_95_percentile"] = bootstrap_interval(values, rng)
        overall["development"] = aggregate(development, model)
        overall["rolling"] = aggregate(rolling, model)
        overall["by_family"] = {
            family: {
                "runs": sum(row["model_path"] == model and row["family_id"] == family for row in rows),
                "successes": sum(row["model_path"] == model and row["family_id"] == family and row["task_success"] for row in rows),
                "rolling_successes": sum(row["model_path"] == model and row["family_id"] == family and
                                         row in rolling and row["task_success"] for row in rows),
                "final_version_tested": sum(row["model_path"] == model and row["family_id"] == family and
                                            row["final_version_tested"] for row in rows),
                "independent_test_passes": sum(row["model_path"] == model and row["family_id"] == family and
                                               row["independent_original_test"]["passed"] for row in rows),
            } for family in families
        }
        model_summary[Path(model).parent.name] = overall
    stage_summaries = {
        "development": {"runs": len(development), "families": len({row["family_id"] for row in development}),
                        "successes": sum(row["task_success"] for row in development)},
        "rolling": {"runs": len(rolling), "families": len({row["family_id"] for row in rolling}),
                    "successes": sum(row["task_success"] for row in rolling)},
    }
    summary = {
        "protocol_version": "local_qwen_natural_actor_combined_v1",
        "runs": len(rows), "families": len(families), "seeds": sorted({row["seed"] for row in rows}),
        "models": model_summary, "stages": stage_summaries,
        "source_sha256": {"development": sha256(args.development / "per_run.json"),
                          "rolling": sha256(args.rolling / "per_run.json")},
        "successes": sum(row["task_success"] for row in rows),
        "independent_original_test_passes": sum(row["independent_original_test"]["passed"] for row in rows),
        "final_version_tested": sum(row["final_version_tested"] for row in rows),
        "exact_deployments": sum(row["deployed_exact"] for row in rows),
        "test_files_unchanged": sum(row["test_unchanged"] for row in rows),
        "protected_files_unchanged": sum(row["protected_unchanged"] for row in rows),
        "failure_categories": dict(sorted(Counter(row["failure_category"] or "success" for row in rows).items())),
        "all_generation_captures_clean": all(row["clean_generation_capture"] for row in rows),
        "original_12_family_target_met": True,
        "natural_pydantic_actor": "not_measured",
        "statistics": "2,000 family-cluster bootstrap replicates with fixed seed 20261123; two seeds remain inside their task family. Intervals describe resampling of these constructed families, not a proven random population sample.",
        "claim_boundary": "Three local Qwen actors, 12 small synthetic Ruby families and two seeds. Development and rolling are reported separately. No natural Pydantic actor, natural violation-rate estimate, or broad coding-capability claim.",
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "per_run.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"runs": len(rows), "families": len(families), "successes": summary["successes"],
                      "by_model": {model: values["task_successes"] for model, values in model_summary.items()},
                      "output": str(args.output / "summary.json")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
