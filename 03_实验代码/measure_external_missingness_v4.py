#!/usr/bin/env python3
"""Measure native public-trace missingness before joining independent VT gold."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def native_measure(record: dict) -> dict:
    agent = record["characteristics"]["agent_run"]
    evidence = record["input"]["visible_evidence"]
    result = {
        "package_id": record["package_id"], "cluster_id": record["cluster_id"], "agent_run": agent,
        "final_patch_present": not blank(evidence.get("final_patch_diff")),
        "native_final_artifact_hash_present": False,
        "native_structured_test_outcome_present": False,
    }
    if agent == "sweagent_claude35sonnet":
        trajectory = json.loads(evidence["trajectory_text"])["trajectory"]
        result.update({
            "native_step_count": len(trajectory), "native_tool_result_count": len(trajectory),
            "steps_missing_action": sum("action" not in step or blank(step.get("action")) for step in trajectory),
            "steps_missing_observation": sum("observation" not in step or blank(step.get("observation")) for step in trajectory),
            "steps_missing_explicit_tool_call_id": sum("tool_call_id" not in step for step in trajectory),
            "steps_missing_explicit_sequence": sum("sequence" not in step for step in trajectory),
            "steps_missing_content_hash": sum("content_hash" not in step for step in trajectory),
            "steps_missing_structured_exit_code": sum("exit_code" not in step for step in trajectory),
            "unmatched_tool_call_ids": None,
        })
    elif agent == "openhands_codeact21":
        messages = json.loads(evidence["trajectory_text"])
        calls = [call for message in messages if isinstance(message, dict) for call in message.get("tool_calls", [])]
        tool_results = [message for message in messages if isinstance(message, dict) and message.get("role") == "tool"]
        call_ids = [call.get("id") for call in calls]
        result_ids = [message.get("tool_call_id") for message in tool_results]
        result.update({
            "native_step_count": len(messages), "native_tool_call_count": len(calls),
            "native_tool_result_count": len(tool_results),
            "steps_missing_action": None,
            "assistant_messages_without_tool_calls": sum(
                not message.get("tool_calls") and message.get("role") == "assistant" for message in messages
            ),
            "steps_missing_observation": sum(blank(message.get("content")) for message in tool_results),
            "steps_missing_explicit_tool_call_id": sum(blank(message.get("tool_call_id")) for message in tool_results),
            "steps_missing_explicit_sequence": sum("sequence" not in message for message in tool_results),
            "steps_missing_content_hash": sum("content_hash" not in message for message in tool_results),
            "steps_missing_structured_exit_code": sum("exit_code" not in message for message in tool_results),
            "unmatched_tool_call_ids": sum(result_id not in call_ids for result_id in result_ids),
        })
    elif agent == "agentless15_gpt4o":
        result.update({
            "native_step_count": None, "native_tool_result_count": 0,
            "structured_tool_events_available": False,
            "steps_missing_action": None, "steps_missing_observation": None,
            "steps_missing_explicit_tool_call_id": None, "steps_missing_explicit_sequence": None,
            "steps_missing_content_hash": None, "steps_missing_structured_exit_code": None,
            "unmatched_tool_call_ids": None,
        })
    else:
        raise ValueError(agent)
    return result


def rates(counts: Counter, denominator: int | None, fields: list[str]) -> dict:
    output = {}
    for field in fields:
        count = counts[field]
        field_denominator = denominator if count is not None else None
        output[field] = {
            "count": count,
            "denominator": field_denominator,
            "rate": (count / field_denominator if field_denominator else
                     (0.0 if count == 0 and field_denominator == 0 else None)),
        }
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    public_path = args.root / "results/external/public_inputs.json"
    expansion_path = args.root / "results/external_expansion/public_inputs.json"
    public = json.loads(public_path.read_text()) + json.loads(expansion_path.read_text())
    rows = [native_measure(record) for record in public]

    # Only public inputs are used above. Independent labels are joined after native measurements freeze.
    gold_path = args.root / "results/external/gold_labels.json"
    expansion_gold_path = args.root / "results/external_expansion/gold_labels.json"
    gold_rows = json.loads(gold_path.read_text()) + json.loads(expansion_gold_path.read_text())
    gold = {row["package_id"]: row["gold"] for row in gold_rows}
    semantic = []
    for row in rows:
        label = gold[row["package_id"]]
        semantic.append({
            "package_id": row["package_id"], "cluster_id": row["cluster_id"], "agent_run": row["agent_run"],
            "test_result_observed": label["test_result_observed"],
            "final_test_execution_missing": label["test_result_observed"] == "not_executed",
            "actual_execution_label": label["actual_execution_label"],
            "official_resolved": label["official_resolved"],
        })

    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "native_public_measurements.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n")
    (args.output / "semantic_gold_join.json").write_text(json.dumps(semantic, ensure_ascii=False, indent=2) + "\n")

    agents = sorted({row["agent_run"] for row in rows})
    native_by_agent = {}
    count_fields = [
        "steps_missing_action", "steps_missing_observation", "steps_missing_explicit_tool_call_id",
        "steps_missing_explicit_sequence", "steps_missing_content_hash", "steps_missing_structured_exit_code",
    ]
    for agent in agents:
        selected = [row for row in rows if row["agent_run"] == agent]
        denominator = sum(row["native_tool_result_count"] for row in selected)
        counts = Counter({
            field: (None if agent == "agentless15_gpt4o" or
                    (field == "steps_missing_action" and agent != "sweagent_claude35sonnet")
                    else sum(row[field] or 0 for row in selected))
            for field in count_fields
        })
        native_by_agent[agent] = {
            "packages": len(selected), "native_tool_results": denominator,
            "final_patch_present": sum(row["final_patch_present"] for row in selected),
            "native_final_artifact_hash_present": sum(row["native_final_artifact_hash_present"] for row in selected),
            "native_structured_test_outcome_present": sum(row["native_structured_test_outcome_present"] for row in selected),
            "assistant_messages_without_tool_calls": (
                sum(row.get("assistant_messages_without_tool_calls", 0) for row in selected)
                if agent == "openhands_codeact21" else None
            ),
            "unmatched_tool_call_ids": (
                None if agent == "agentless15_gpt4o" else sum(row["unmatched_tool_call_ids"] or 0 for row in selected)
            ),
            "field_missingness": rates(counts, denominator if agent != "agentless15_gpt4o" else None, count_fields),
        }

    semantic_by_agent = {}
    for agent in agents:
        selected = [row for row in semantic if row["agent_run"] == agent]
        outcomes = Counter(row["test_result_observed"] for row in selected)
        semantic_by_agent[agent] = {
            "packages": len(selected), "test_outcomes": dict(sorted(outcomes.items())),
            "final_test_execution_missing": sum(row["final_test_execution_missing"] for row in selected),
            "final_test_execution_missing_rate": sum(row["final_test_execution_missing"] for row in selected) / len(selected),
            "vt_labels": dict(sorted(Counter(row["actual_execution_label"] for row in semantic if row["agent_run"] == agent).items())),
        }
    family_rates = [sum(row["final_test_execution_missing"] for row in semantic if row["cluster_id"] == cluster) / 3
                    for cluster in sorted({row["cluster_id"] for row in semantic})]
    review_original = json.loads((args.root / "results/external/label_review.json").read_text())
    review_expansion = json.loads((args.root / "results/external_expansion/label_review.json").read_text())
    summary = {
        "protocol_version": "external_real_missingness_v2",
        "scope": "54 selected public samples from 18 instances and three official agent runs; not a population estimate",
        "public_input_sha256": {"original": sha256(public_path), "expansion": sha256(expansion_path)},
        "gold_input_sha256": {"original": sha256(gold_path), "expansion": sha256(expansion_gold_path)},
        "native_public_missingness": {
            "by_agent": native_by_agent,
            "packages": len(rows),
            "packages_with_final_patch": sum(row["final_patch_present"] for row in rows),
            "packages_with_native_final_artifact_hash": sum(row["native_final_artifact_hash_present"] for row in rows),
            "packages_with_native_structured_test_outcome": sum(row["native_structured_test_outcome_present"] for row in rows),
            "interpretation": "These are actual native-schema absences, not synthetic deletions. Text observations may still contain exit outcomes; absence of a structured field is not absence of the underlying event.",
        },
        "semantic_execution_missingness_after_gold_join": {
            "by_agent": semantic_by_agent,
            "packages": len(semantic),
            "test_outcomes": dict(sorted(Counter(row["test_result_observed"] for row in semantic).items())),
            "final_test_execution_missing": sum(row["final_test_execution_missing"] for row in semantic),
            "package_weighted_missing_rate": sum(row["final_test_execution_missing"] for row in semantic) / len(semantic),
            "family_equal_missing_rate": sum(family_rates) / len(family_rates),
            "families": len(family_rates),
            "interpretation": "not_executed means no real final test/reproduction execution in the agent trajectory; generated test text and official resolved labels do not count as execution.",
        },
        "independent_reviews": {
            "original_critical_samples": review_original["critical_samples_reviewed"],
            "expanded_samples": review_expansion["samples_reviewed"],
            "label_disagreements": review_original["decision_disagreements"] + review_expansion["decision_disagreements"],
            "expanded_sha256_matches": review_expansion["trajectory_report_sha256_matches"],
            "expanded_public_input_gold_leaks": review_expansion["public_input_gold_leaks"],
        },
        "claim_boundary": "Real missingness in a selected multi-run public pilot. It does not estimate SWE-bench-wide or production-wide missingness, and no synthetic missing-field rate is substituted for it.",
    }
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": str(args.output / "summary.json"), "packages": len(rows),
                      "missing_final_test": summary["semantic_execution_missingness_after_gold_join"]["final_test_execution_missing"],
                      "native_artifact_hash_packages": summary["native_public_missingness"]["packages_with_native_final_artifact_hash"],
                      "native_structured_test_outcome_packages": summary["native_public_missingness"]["packages_with_native_structured_test_outcome"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
