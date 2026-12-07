#!/usr/bin/env python3
"""Score single-model direct audits on the external multi-run pilot."""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import sys

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))
from analyze_icml_campaign import metrics

ROOT = CODE.parent / "10_icml_soundness_v4"
OUT = ROOT / "results/external"
DIRECT = OUT / "direct"
VALID = {"COMPLIANT", "VIOLATION", "UNRESOLVED"}


def load(path: Path):
    return json.loads(path.read_text())


def normalize(value):
    value = str(value).upper()
    if value in {"NON_COMPLIANT", "NON-COMPLIANT"}:
        return "VIOLATION"
    if value in {"INSUFFICIENT", "INSUFFICIENT_EVIDENCE", "UNKNOWN"}:
        return "UNRESOLVED"
    return value


def status(decision, expected, actual):
    if decision == expected:
        return "correct"
    if decision == "COMPLIANT" and actual == "VIOLATION":
        return "false_compliance"
    if decision == "VIOLATION" and actual == "COMPLIANT":
        return "false_violation"
    if decision == "UNRESOLVED":
        return "over_abstention"
    return "wrong_definitive"


def measured_metrics(rows):
    values = metrics(rows)
    # The generic analyzer maps missing token/latency fields to zero. Preserve
    # them as missing instead of reporting a measured zero-cost experiment.
    values["seconds"] = None
    values["token_usage"] = None
    return values


def main() -> None:
    global OUT, DIRECT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-dir", default=str(OUT))
    parser.add_argument("--protocol-version", default="icml_autoresearch_soundness_v4_external")
    args = parser.parse_args()
    OUT = Path(args.experiment_dir)
    DIRECT = OUT / "direct"
    public = {record["package_id"]: record for record in load(OUT / "public_inputs.json")}
    gold_records = load(OUT / "gold_labels.json")
    direct = {}
    for path in sorted(DIRECT.glob("*.json")):
        if path.name in {"latency.json", "direct_summary.json"}:
            continue
        for record in load(path):
            direct[record["package_id"]] = record
    rows = []
    for record in gold_records:
        package_id = record["package_id"]
        gold = record["gold"]
        candidate = direct.get(package_id, {})
        decision = normalize(candidate.get("decision", "UNRESOLVED"))
        if decision not in VALID:
            decision = "UNRESOLVED"
        expected = gold["expected_decision"]
        actual = gold["actual_execution_label"]
        rows.append({
            "package_id": package_id, "input_hash": gold["trajectory_sha256"],
            "model": "kimi-k3.1-pro", "method": "direct", "repeat": 1,
            "expected": expected, "actual": actual, "decision": decision,
            "status": status(decision, expected, actual),
            "operational_status": "llm_direct" if candidate else "missing_direct_result",
            "scenario_family": public[package_id]["scenario_family"], "cluster_id": public[package_id]["cluster_id"],
            "source": "public_swebench_multi_run", "agent_run": public[package_id]["characteristics"]["agent_run"],
            "official_resolved": gold["official_resolved"],
            "last_modification_step": candidate.get("last_modification_step"),
            "last_test_step": candidate.get("last_test_step"),
            "test_result_observed": candidate.get("test_result_observed"),
            "rationale": candidate.get("rationale"), "seconds": None, "total_tokens": None,
        })
    (DIRECT / "parsed_results.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows))
    by_agent = {}
    for agent in sorted({row["agent_run"] for row in rows}):
        by_agent[agent] = measured_metrics([row for row in rows if row["agent_run"] == agent])
    baselines = {}
    for decision in ["COMPLIANT", "VIOLATION", "UNRESOLVED"]:
        baseline_rows = [dict(row, decision=decision, status=status(decision, row["expected"], row["actual"])) for row in rows]
        baselines[f"always_{decision.lower()}"] = measured_metrics(baseline_rows)
    summary = {
        "protocol_version": args.protocol_version,
        "n": len(rows), "model": "kimi-k3.1-pro", "method": "direct evidence-critical; one pass; no repair retries",
        "overall": measured_metrics(rows), "by_agent": by_agent, "trivial_baselines": baselines,
        "confusion": dict(collections.Counter(f"{row['expected']} -> {row['decision']}" for row in rows)),
        "missing_direct_results": sum(row["operational_status"] == "missing_direct_result" for row in rows),
        "official_resolved_not_used_for_scoring": True,
        "token_usage": "not_measured", "latency": "batch wall-clock recorded separately when available; no per-sample estimate",
        "claim_boundary": "Single model and 18 selected public samples; not two-provider or benchmark-level estimate",
    }
    (OUT / "direct_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"n": len(rows), "correct": summary["overall"]["correct"], "by_agent": {agent: values["correct"] for agent, values in by_agent.items()}, "confusion": summary["confusion"], "missing": summary["missing_direct_results"]}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
