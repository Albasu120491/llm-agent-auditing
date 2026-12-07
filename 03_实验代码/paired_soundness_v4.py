#!/usr/bin/env python3
"""Same-world family-clustered paired comparisons for soundness-v4."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import re
import sys

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))
from analyze_icml_campaign import paired_analysis

ROOT = CODE.parent / "10_icml_soundness_v4"
LOGGER = re.compile(r"__(?:native|minimal|verbose|proof_aware)__")
METRICS = ["identifiable_correct_coverage", "unsupported_compliance_rate", "false_compliance_rate", "definitive_rate"]


def normalized(rows, left, right):
    result = []
    for row in rows:
        if row["method"] not in {left, right}:
            continue
        item = copy.deepcopy(row)
        key = LOGGER.sub("__", row["package_id"], count=1)
        item["package_id"] = key
        item["input_hash"] = key
        item["model"] = "deterministic_v4_pair"
        result.append(item)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parsed-results", default=str(ROOT / "results/final_sealed/evaluation/parsed_results.jsonl"))
    parser.add_argument("--output", default=str(ROOT / "results/final_sealed/paired_statistics.json"))
    parser.add_argument("--protocol-version", default="icml_autoresearch_soundness_v4_round6")
    args = parser.parse_args()
    input_path = Path(args.parsed_results)
    rows = [json.loads(line) for line in input_path.read_text().splitlines() if line.strip()]
    comparisons = []
    for left, right in [("native_online_rule_v4", "minimal_online_rule_v4"), ("native_online_rule_v4", "proof_aware_online_rule_v4"), ("full_schema_v4", "local_proof_v4")]:
        paired = normalized(rows, left, right)
        for metric in METRICS:
            item = paired_analysis(paired, left, right, metric)
            item["pairing"] = "same family, execution and view; logger segment removed; deterministic logger name is not a model"
            item["role"] = "pre_registered" if left.startswith("native") else "deterministic_diagnostic"
            comparisons.append(item)
    ordered = sorted((item for item in comparisons if item["paired_permutation_p"] is not None), key=lambda item: item["paired_permutation_p"])
    for rank, item in enumerate(ordered, 1):
        item["holm_significant_0_05"] = item["paired_permutation_p"] <= 0.05 / (len(ordered) - rank + 1)
    full_cascade_differences = []
    grouped = {}
    for row in rows:
        if row["method"] in {"full_schema_v4", "gold_free_cascade_v4"}:
            grouped.setdefault(row["package_id"], {})[row["method"]] = row
    for package_id, methods in grouped.items():
        full, cascade = methods.get("full_schema_v4"), methods.get("gold_free_cascade_v4")
        if not full or not cascade or full["decision"] != cascade["decision"] or full["status"] != cascade["status"]:
            full_cascade_differences.append(package_id)
    output = {
        "protocol_version": args.protocol_version,
        "analysis_policy": "2000 family-cluster bootstrap draws and 10000 sign-flip permutations; primary repeat 1; Holm 5%",
        "comparisons": comparisons,
        "full_cascade_decision_differences": full_cascade_differences,
    }
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(path), "full_cascade_decision_differences": len(full_cascade_differences), "comparisons": comparisons}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
