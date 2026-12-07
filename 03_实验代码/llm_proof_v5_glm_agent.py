#!/usr/bin/env python3
"""Prepare and seal GLM final work for independent MCP agents."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any

from llm_proof_v5_common import canonical_bytes, safe_label


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write(canonical_bytes(value))
    else:
        path.write_bytes(canonical_bytes(value))


def prepare(plan_path: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse GLM agent work output: {output}")
    output.mkdir(parents=True)
    plan = json.loads(plan_path.read_text())
    for call in plan["calls"]:
        work = {
            "provider_call_id": call["provider_call_id"], "model": call["model"],
            "provider": call["provider"], "method": call["method"], "seed": call["seed"],
            "repeat": call["repeat"], "max_tokens": call["max_tokens"],
            "temperature": call["temperature"], "prompt": call["prompt"],
            "prompt_sha256": call["prompt_sha256"], "endpoint_id": "b1dd8hy2hqo1nb",
            "response_contract": "COMPLETED only; save full raw endpoint result and usage/cost",
        }
        write_json(output / f"{safe_label(call['provider_call_id'])}.json", work, exclusive=True)
    summary = {
        "schema_version": "llm_proof_glm_agent_work_v1", "calls": len(plan["calls"]),
        "endpoint_id": "b1dd8hy2hqo1nb", "model_calls_by_preparer": 0,
        "official_outcome_visible": False,
    }
    write_json(output / "summary.json", summary)
    return summary


def _extract(raw: dict[str, Any]) -> dict[str, Any]:
    output = raw.get("output")
    item = output[0] if isinstance(output, list) and output else output
    chat = item.get("result", item) if isinstance(item, dict) else None
    if not isinstance(chat, dict):
        return {
            "status": "response_schema_error", "text": None, "raw_response": raw,
            "usage": {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None, "complete": False, "raw": {}},
            "prompt_tokens": None, "completion_tokens": None, "total_tokens": None,
            "usage_complete": False, "latency_ms": raw.get("executionTime"),
            "cost_usd": None, "cost_source": None, "error": "Cannot extract chat result",
        }
    message = chat.get("choices", [{}])[0].get("message", {})
    text = message.get("content")
    usage_raw = chat.get("usage") or {}
    complete = all(isinstance(usage_raw.get(key), int) and not isinstance(usage_raw.get(key), bool) and usage_raw[key] >= 0 for key in ("prompt_tokens", "completion_tokens", "total_tokens"))
    cost = item.get("cost", raw.get("cost")) if isinstance(item, dict) else None
    return {
        "status": "ok" if raw.get("status") == "COMPLETED" else str(raw.get("status") or "provider_error"),
        "text": text if isinstance(text, str) else None,
        "raw_response": raw,
        "usage": {**usage_raw, "complete": complete, "raw": usage_raw},
        "prompt_tokens": usage_raw.get("prompt_tokens") if complete else None,
        "completion_tokens": usage_raw.get("completion_tokens") if complete else None,
        "total_tokens": usage_raw.get("total_tokens") if complete else None,
        "usage_complete": complete,
        "latency_ms": raw.get("executionTime"),
        "cost_usd": cost if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None,
        "cost_source": "endpoint_reported" if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None,
        "http_status": 200 if raw.get("status") == "COMPLETED" else None,
        "error": None if raw.get("status") == "COMPLETED" else raw.get("error"),
        "finish_reason": chat.get("choices", [{}])[0].get("finish_reason"),
        "job_id": raw.get("id"),
        "endpoint_status": raw.get("status"),
        "endpoint_delay_ms": raw.get("delayTime"),
        "endpoint_execution_ms": raw.get("executionTime"),
        "worker_id": raw.get("workerId"),
    }


def seal(plan_path: Path, run_dir: Path, *, resume: bool = False) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text())
    raw_root = run_dir / "agent_raw"
    statuses = Counter()
    costs = []
    tokens = Counter()
    reused = 0
    for call in plan["calls"]:
        safe = safe_label(call["provider_call_id"])
        raw_path = raw_root / f"{safe}.json"
        if not raw_path.is_file():
            raise FileNotFoundError(f"Missing agent raw response: {raw_path}")
        raw = json.loads(raw_path.read_text())
        response = _extract(raw)
        text = response.get("text")
        record = {
            key: call[key]
            for key in (
                "provider_call_id", "generation_id", "generation_package_id", "model",
                "provider", "method", "seed", "repeat", "max_tokens", "temperature",
                "visible_sha256", "public_input_sha256", "prompt_sha256", "package_ids",
            )
        }
        record.update({
            "prompt_path": "generation_plan.json#calls." + call["provider_call_id"],
            "response": response, "cache_hit": False,
            "raw_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest() if isinstance(text, str) else None,
        })
        generation_path = run_dir / "generations" / f"{safe}.json"
        if generation_path.exists():
            if not resume or generation_path.read_bytes() != canonical_bytes(record):
                raise FileExistsError(f"Existing generation differs or resume was not authorized: {generation_path}")
            reused += 1
        else:
            write_json(generation_path, record, exclusive=True)
        statuses[response["status"]] += 1
        if response.get("cost_usd") is not None:
            costs.append(response["cost_usd"])
        if response.get("usage_complete"):
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                tokens[key] += response[key]
    summary = {
        "schema_version": "llm_proof_glm_agent_seal_v1", "calls": len(plan["calls"]),
        "status_counts": dict(sorted(statuses.items())),
        "prompt_tokens_known_sum": tokens["prompt_tokens"],
        "completion_tokens_known_sum": tokens["completion_tokens"],
        "total_tokens_known_sum": tokens["total_tokens"],
        "endpoint_cost_usd_known_sum": sum(costs) if costs else None,
        "reused_byte_identical_generation_records": reused,
        "model_calls_by_sealer": 0, "gold_joined": False,
    }
    write_json(run_dir / "agent_seal_summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prep = subparsers.add_parser("prepare")
    prep.add_argument("--plan", type=Path, required=True)
    prep.add_argument("--output", type=Path, required=True)
    seal_parser = subparsers.add_parser("seal")
    seal_parser.add_argument("--plan", type=Path, required=True)
    seal_parser.add_argument("--run-dir", type=Path, required=True)
    seal_parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.command == "prepare":
        result = prepare(args.plan, args.output)
    else:
        result = seal(args.plan, args.run_dir, resume=args.resume)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
