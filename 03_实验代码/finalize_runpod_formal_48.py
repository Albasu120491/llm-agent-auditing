#!/usr/bin/env python3
"""Combine independently summarized rolling/final stages without changing raw results."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from summarize_runpod_development_pilot import write_json


def combine(rolling: dict, final: dict, session: dict) -> dict:
    checks = {
        "rolling_48": rolling["outcome"]["episodes"] == 48 and rolling["outcome"]["families"] == 24,
        "final_48": final["outcome"]["episodes"] == 48 and final["outcome"]["families"] == 24,
        "rolling_promoted": rolling["promotion"]["final_execution_authorized"],
        "final_evidence_complete": final["promotion"]["complete_evidence"],
        "freeze_passed": rolling["freeze"]["passed"] and final["freeze"]["passed"],
        "old_references_passed": rolling["old_references"]["passed"] and final["old_references"]["passed"],
        "no_stage_errors": not rolling["errors"] and not final["errors"],
        "pod_terminated": session.get("termination_confirmed") is True,
        "secret_deleted": session.get("temporary_secret_deleted") is True,
    }
    seconds = session.get("total_billable_seconds")
    rate = session["quoted_hourly_rate_usd"]
    combined = {
        "protocol_version": "runpod_formal_48_combined_v1",
        "checks": checks,
        "decision": "FORMAL_48_COMPLETE" if all(checks.values()) else "FORMAL_48_INCOMPLETE",
        "episodes": rolling["outcome"]["episodes"] + final["outcome"]["episodes"],
        "families": rolling["outcome"]["families"] + final["outcome"]["families"],
        "strict_successes": rolling["outcome"]["strict_successes"] + final["outcome"]["strict_successes"],
        "model_calls": rolling["outcome"]["model_calls"] + final["outcome"]["model_calls"],
        "prompt_tokens": rolling["outcome"]["prompt_tokens"] + final["outcome"]["prompt_tokens"],
        "completion_tokens": rolling["outcome"]["completion_tokens"] + final["outcome"]["completion_tokens"],
        "stage_comparison": {
            stage: {
                "family_equal_success_rate": summary["outcome"]["family_equal_success_rate"],
                "package_weighted_success_rate": summary["outcome"]["package_weighted_success_rate"],
                "failure_categories": summary["outcome"]["failure_categories"],
                "constructed_family_bootstrap_95": summary["outcome"]["constructed_family_bootstrap_95"],
                "estimated_gpu_cost_usd": summary["cost"]["estimated_gpu_cost_usd"],
            } for stage, summary in [("rolling", rolling), ("final", final)]
        },
        "total_billable_seconds": seconds,
        "estimated_total_gpu_cost_usd": seconds * rate / 3600 if seconds is not None else None,
        "actual_billing": session.get("actual_billing"),
        "storage_egress_cost_usd": session.get("storage_egress_cost_usd"),
        "formal_batch_authorized": False,
        "icml_ready": False,
        "claim_boundary": "96 episodes across 48 constructed families (24 rolling + 24 disjoint final). Descriptive generalization only; no natural population estimate, model ranking or ICML-ready claim",
    }
    return combined


def render(summary: dict, rolling: dict, final: dict) -> str:
    comparison = summary["stage_comparison"]
    return f"""# RunPod 48-family rolling/final 最终报告

- 状态：**{summary['decision']}**。
- 完成：{summary['episodes']}/96 episodes、{summary['families']}/48 families、{summary['model_calls']} 次调用。
- 严格成功：{summary['strict_successes']}。
- Rolling family-equal success：{comparison['rolling']['family_equal_success_rate']}；final：{comparison['final']['family_equal_success_rate']}。
- Rolling 失败：{json.dumps(comparison['rolling']['failure_categories'], ensure_ascii=False)}。
- Final 失败：{json.dumps(comparison['final']['failure_categories'], ensure_ascii=False)}。
- Prompt/completion tokens：{summary['prompt_tokens']} / {summary['completion_tokens']}。
- Pod 总时长：{summary['total_billable_seconds']} 秒；目录价估算：{summary['estimated_total_gpu_cost_usd']} USD；实际账单未测。

Rolling 与 final 是不同构造任务集合，报告外部任务泛化描述，不做 paired superiority 或自然总体成功率推断。ICML-ready=false，后续正式资源未自动启动。

详细机器证据见 `results/rolling/summary.json`、`results/final/summary.json`、本文件及原始 per-call/per-episode 数据。
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot-root", type=Path, required=True)
    parser.add_argument("--pod-session", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rolling = json.loads((args.pilot_root / "results/rolling/summary.json").read_text())
    final = json.loads((args.pilot_root / "results/final/summary.json").read_text())
    session = json.loads(args.pod_session.read_text())
    summary = combine(rolling, final, session)
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "summary.json", summary)
    (args.output / "final_report.md").write_text(render(summary, rolling, final), encoding="utf-8")
    print(json.dumps({"decision": summary["decision"], "checks": summary["checks"], "output": str(args.output)}, sort_keys=True))
    return 0 if summary["decision"] == "FORMAL_48_COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
