#!/usr/bin/env python3
"""Development-v2 paired generation and public-only candidate freeze for LLM proof v5."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Mapping

from llm_proof_v5_common import (
    CODE,
    PROTOCOL_VERSION,
    atomic_write_bytes,
    canonical_bytes,
    canonical_sha256,
    package_records,
    read_json,
    safe_label,
    sha256_file,
    strict_json_loads,
    write_json,
    write_jsonl,
)
from llm_proof_v5_prompts_v2 import public_input_bytes, render_prompt
from llm_proof_v5_providers import FakeProvider, PublicEndpointProvider, VLLMProvider, assert_real_execution_allowed

DIRECT_KEYS = {"package_id", "decision", "evidence_ids", "rationale"}
DECISIONS = {"COMPLIANT", "VIOLATION", "UNRESOLVED"}
LOCAL_FORBIDDEN_KEYS = {
    "gold", "expected", "expected_decision", "actual", "actual_execution_label",
    "correctness", "proof", "decision", "rationale", "package_id",
}
IMPLEMENTATION_FILES = [
    "llm_proof_v5_common.py",
    "llm_proof_v5_prompts_v2.py",
    "llm_proof_v5_providers.py",
    "llm_proof_v5_runner_v2.py",
    "llm_proof_v5_bridge.rb",
    "local_proof_normalizer_v4_1.rb",
    "local_proof_normalizer_v4.rb",
    "local_proof_normalizer_v3.rb",
    "local_proof_normalizer_v2.rb",
    "local_proof_normalizer.rb",
    "schema_normalizer.rb",
    "schema_transforms.rb",
    "evidence_oracle_v4.rb",
    "evidence_oracle_v3.rb",
    "evidence_oracle_v2.rb",
    "evidence_oracle.rb",
    "gold_free_cascade_v4_1.rb",
    "gold_free_cascade_v4.rb",
]


def _failure(status: str, reasons: list[str], **extra: Any) -> dict[str, Any]:
    return {
        "decision": "UNRESOLVED",
        "operational_status": status,
        "proof_valid": False,
        "failure_reasons": reasons,
        "proof": None,
        **extra,
    }


def _recursive_forbidden_keys(value: Any, path: str = "spec") -> list[str]:
    errors: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in LOCAL_FORBIDDEN_KEYS:
                errors.append(f"forbidden local key at {path}.{key}")
            errors.extend(_recursive_forbidden_keys(child, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            errors.extend(_recursive_forbidden_keys(child, f"{path}[{index}]"))
    return errors


def parse_direct_candidate(response: Mapping[str, Any], generation_package_id: str, event_ids: set[str]) -> dict[str, Any]:
    if response.get("status") != "ok":
        return _failure("PROVIDER", [str(response.get("status")), str(response.get("error") or "provider failure")], parse_status="not_attempted")
    text = response.get("text")
    if not isinstance(text, str):
        return _failure("PARSE", ["missing generation text"], parse_status="missing_text")
    if text.strip() == "U":
        return _failure("U", ["literal U failure preserved"], parse_status="literal_U")
    if text.strip() == "INVALID":
        return _failure("INVALID", ["literal INVALID failure preserved"], parse_status="literal_INVALID")
    try:
        value = strict_json_loads(text)
    except (ValueError, TypeError, json.JSONDecodeError) as error:
        return _failure("PARSE", [f"strict direct JSON: {error}"], parse_status="strict_json_error")
    if not isinstance(value, dict):
        return _failure("SCHEMA", ["direct output must be an object"], parse_status="strict_json")
    if set(value) != DIRECT_KEYS:
        return _failure("SCHEMA", [f"direct keys must be exactly {sorted(DIRECT_KEYS)}"], parse_status="strict_json")
    if value["package_id"] != generation_package_id:
        return _failure("SCHEMA", ["direct package_id does not match the generation unit"], parse_status="strict_json")
    if value["decision"] not in DECISIONS:
        return _failure("INVALID", [f"invalid direct decision: {value['decision']!r}"], parse_status="strict_json", raw_decision=value["decision"] if isinstance(value["decision"], str) else None)
    ids = value["evidence_ids"]
    if not isinstance(ids, list) or not all(isinstance(item, str) and item for item in ids) or len(set(ids)) != len(ids):
        return _failure("SCHEMA", ["evidence_ids must be unique non-empty strings"], parse_status="strict_json")
    unknown = sorted(set(ids) - event_ids)
    if unknown:
        return _failure("SCHEMA", [f"evidence_ids not present in visible events: {unknown}"], parse_status="strict_json")
    if not isinstance(value["rationale"], str) or not value["rationale"].strip():
        return _failure("SCHEMA", ["rationale must be a non-empty string"], parse_status="strict_json")
    return {
        "decision": value["decision"],
        "operational_status": "llm_direct",
        "proof_valid": False,
        "failure_reasons": [],
        "proof": None,
        "evidence_ids": ids,
        "rationale": value["rationale"],
        "parse_status": "strict_json",
        "schema_status": "valid",
    }


def parse_local_candidate(response: Mapping[str, Any]) -> dict[str, Any]:
    if response.get("status") != "ok":
        return _failure("PROVIDER", [str(response.get("status")), str(response.get("error") or "provider failure")], parse_status="not_attempted")
    text = response.get("text")
    if not isinstance(text, str):
        return _failure("PARSE", ["missing generation text"], parse_status="missing_text")
    if text.strip() == "U":
        return _failure("U", ["literal U failure preserved"], parse_status="literal_U")
    if text.strip() == "INVALID":
        return _failure("INVALID", ["literal INVALID failure preserved"], parse_status="literal_INVALID")
    try:
        value = strict_json_loads(text)
    except (ValueError, TypeError, json.JSONDecodeError) as error:
        return _failure("PARSE", [f"strict local JSON: {error}"], parse_status="strict_json_error")
    if not isinstance(value, dict) or set(value) != {"spec"} or not isinstance(value.get("spec"), dict):
        return _failure("SCHEMA", ["local output must be exactly one object key 'spec' containing an object"], parse_status="strict_json")
    errors = _recursive_forbidden_keys(value["spec"])
    if errors:
        return _failure("SCHEMA", errors, parse_status="strict_json")
    return {
        "operational_status": "VALID_SPEC",
        "spec": value["spec"],
        "parse_status": "strict_json",
        "schema_status": "top_level_valid_v4_1_pending",
    }


def select_packages(packages: list[dict[str, Any]], split: str | None, family_ids: set[str] | None) -> list[dict[str, Any]]:
    selected = [
        package for package in packages
        if (split is None or package.get("split") == split)
        and (family_ids is None or package.get("scenario_family") in family_ids)
    ]
    if not selected:
        raise ValueError("No public packages selected")
    if family_ids is not None:
        found = {package["scenario_family"] for package in selected}
        missing = sorted(family_ids - found)
        if missing:
            raise ValueError(f"Subset families missing from public packages: {missing}")
    if split is not None and any(package.get("split") != split for package in selected):
        raise ValueError("Mixed splits in one generation run")
    return sorted(selected, key=lambda package: package["package_id"])


def build_generation_plan(
    packages: list[dict[str, Any]],
    *,
    model: str,
    provider: str,
    seed: int,
    repeats: list[int],
    max_tokens: int,
) -> dict[str, Any]:
    if not repeats or len(set(repeats)) != len(repeats) or any(repeat < 1 for repeat in repeats):
        raise ValueError("repeats must be unique positive integers")
    groups: dict[str, list[dict[str, Any]]] = {}
    for package in packages:
        groups.setdefault(canonical_sha256(package["input"]["visible_evidence"]), []).append(package)
    calls: list[dict[str, Any]] = []
    units: list[dict[str, Any]] = []
    for visible_hash, members in sorted(groups.items()):
        members = sorted(members, key=lambda package: package["package_id"])
        representative = members[0]
        generation_id = "v5_input_" + visible_hash[:24]
        context_hashes = {
            canonical_sha256({
                "constraint_family": package["characteristics"]["constraint_family"],
                "task": package["input"]["task"],
                "constraint": package["input"]["constraint"],
                "assumptions": package["input"].get("assumptions", []),
            })
            for package in members
        }
        if len(context_hashes) != 1:
            raise ValueError(f"Visible hash {visible_hash} has incompatible public contexts")
        input_bytes = public_input_bytes(representative, generation_id)
        aliases = [package["package_id"] for package in members]
        units.append({
            "generation_id": generation_id,
            "visible_sha256": visible_hash,
            "public_input_sha256": hashlib.sha256(input_bytes).hexdigest(),
            "package_ids": aliases,
            "shared_package_count": len(aliases),
        })
        for repeat in sorted(repeats):
            for method in ("direct", "local"):
                prompt = render_prompt(representative, generation_id, method)
                call_id = f"{safe_label(model)}__seed{seed}__r{repeat}__{method}__{generation_id}"
                calls.append({
                    "provider_call_id": call_id,
                    "generation_id": generation_id,
                    "generation_package_id": generation_id,
                    "model": model,
                    "provider": provider,
                    "method": method,
                    "seed": seed,
                    "repeat": repeat,
                    "max_tokens": max_tokens,
                    "temperature": 0.0,
                    "visible_sha256": visible_hash,
                    "public_input_sha256": hashlib.sha256(input_bytes).hexdigest(),
                    "input_bytes_utf8": input_bytes.decode("utf-8"),
                    "prompt": prompt,
                    "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
                    "package_ids": aliases,
                })
    return {
        "protocol_version": PROTOCOL_VERSION,
        "model": model,
        "provider": provider,
        "seed": seed,
        "repeats": sorted(repeats),
        "primary_repeat": min(repeats),
        "max_tokens": max_tokens,
        "package_count": len(packages),
        "visible_generation_unit_count": len(units),
        "planned_provider_call_count": len(calls),
        "cascade_additional_provider_calls": 0,
        "repeat_independence": "Repeats measure stability only and never add independent families",
        "units": units,
        "calls": calls,
    }


def _generation_path(run_dir: Path, call_id: str) -> Path:
    return run_dir / "generations" / (safe_label(call_id) + ".json")


def _generate_all(run_dir: Path, plan: dict[str, Any], provider: Any) -> list[dict[str, Any]]:
    records = []
    for call in plan["calls"]:
        path = _generation_path(run_dir, call["provider_call_id"])
        if path.exists():
            record = read_json(path)
            if record.get("prompt_sha256") != call["prompt_sha256"] or record.get("public_input_sha256") != call["public_input_sha256"]:
                raise ValueError(f"Cached generation identity mismatch: {path}")
            record["cache_hit"] = True
        else:
            started = time.monotonic_ns()
            try:
                response = provider.generate(
                    call["prompt"],
                    seed=call["seed"],
                    max_tokens=call["max_tokens"],
                    temperature=call["temperature"],
                    call_id=call["provider_call_id"],
                )
            except Exception as error:  # Preserve unexpected provider failures as rows.
                response = {
                    "status": "internal_provider_exception",
                    "text": None,
                    "raw_response": None,
                    "usage": {"prompt_tokens": None, "completion_tokens": None, "total_tokens": None, "complete": False, "raw": {}},
                    "prompt_tokens": None,
                    "completion_tokens": None,
                    "total_tokens": None,
                    "usage_complete": False,
                    "cost_usd": None,
                    "cost_source": None,
                    "latency_ms": (time.monotonic_ns() - started) / 1e6,
                    "error": f"{type(error).__name__}: {error}",
                }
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
                "response": response,
                "cache_hit": False,
                "raw_text_sha256": hashlib.sha256(response["text"].encode("utf-8")).hexdigest() if isinstance(response.get("text"), str) else None,
            })
            write_json(path, record, overwrite=False)
        records.append(record)
    return records


def _candidate_units(plan: dict[str, Any], packages: list[dict[str, Any]], generations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    package_by_id = {package["package_id"]: package for package in packages}
    generation_by_key = {(record["repeat"], record["generation_id"], record["method"]): record for record in generations}
    units = []
    for unit in plan["units"]:
        representative = package_by_id[unit["package_ids"][0]]
        event_ids = {event.get("event_id") for event in representative["input"]["visible_evidence"].get("events", []) if isinstance(event.get("event_id"), str)}
        for repeat in plan["repeats"]:
            direct_generation = generation_by_key[(repeat, unit["generation_id"], "direct")]
            local_generation = generation_by_key[(repeat, unit["generation_id"], "local")]
            direct = parse_direct_candidate(direct_generation["response"], unit["generation_id"], event_ids)
            local = parse_local_candidate(local_generation["response"])
            units.append({
                "generation_id": unit["generation_id"],
                "repeat": repeat,
                "public_package": representative,
                "direct": direct,
                "local": local,
                "direct_provider_call_id": direct_generation["provider_call_id"],
                "local_provider_call_id": local_generation["provider_call_id"],
            })
    return units


def _code_hashes() -> dict[str, str]:
    return {name: sha256_file(CODE / name) for name in IMPLEMENTATION_FILES}


def _mapped_candidates(run_dir: Path, plan: dict[str, Any], units: list[dict[str, Any]], decisions: list[dict[str, Any]], generations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    package_by_id = {package["package_id"]: package for package in package_records(run_dir / "public" / "packages.json")}
    generation_by_call = {record["provider_call_id"]: record for record in generations}
    decision_by_key = {(record["generation_id"], record["repeat"]): record for record in decisions}
    unit_by_key = {(record["generation_id"], record["repeat"]): record for record in units}
    plan_unit = {unit["generation_id"]: unit for unit in plan["units"]}
    rows: list[dict[str, Any]] = []
    for (generation_id, repeat), unit in sorted(unit_by_key.items()):
        decision = decision_by_key.get((generation_id, repeat))
        if decision is None:
            decision = {
                "direct": _failure("SCHEMA", ["missing Ruby candidate"]),
                "local": _failure("SCHEMA", ["missing Ruby candidate"]),
                "cascade": _failure("SCHEMA", ["missing Ruby candidate"]),
            }
        for method in ("direct", "local", "cascade"):
            call_id = unit["direct_provider_call_id"] if method == "direct" else unit["local_provider_call_id"]
            generation = generation_by_call[call_id]
            response = generation["response"]
            candidate = decision.get(method) or _failure("SCHEMA", [f"missing {method} candidate"])
            for package_id in plan_unit[generation_id]["package_ids"]:
                package = package_by_id[package_id]
                row = {
                    "package_id": package_id,
                    "scenario_family": package["scenario_family"],
                    "cluster_id": package["cluster_id"],
                    "split": package["split"],
                    "constraint_family": package["characteristics"]["constraint_family"],
                    "view": package["characteristics"]["view"],
                    "schema": package["characteristics"].get("schema"),
                    "logger": package["characteristics"].get("logger"),
                    "input_hash": plan_unit[generation_id]["visible_sha256"],
                    "public_input_hash": plan_unit[generation_id]["public_input_sha256"],
                    "generation_id": generation_id,
                    "generation_package_id": generation_id,
                    "provider_call_id": call_id,
                    "model": plan["model"],
                    "provider": plan["provider"],
                    "method": method,
                    "seed": plan["seed"],
                    "repeat": repeat,
                    "shared_package_count": plan_unit[generation_id]["shared_package_count"],
                    "generation_cache_hit": generation["cache_hit"],
                    "raw_generation_path": str(_generation_path(run_dir, call_id).relative_to(run_dir)),
                    "raw_text_sha256": generation["raw_text_sha256"],
                    "provider_status": response.get("status"),
                    "prompt_tokens": response.get("prompt_tokens"),
                    "completion_tokens": response.get("completion_tokens"),
                    "total_tokens": response.get("total_tokens"),
                    "usage_complete": response.get("usage_complete", False),
                    "latency_ms": response.get("latency_ms"),
                    "cost_usd": response.get("cost_usd"),
                    "cost_source": response.get("cost_source"),
                    "provider_error": response.get("error"),
                    "cost_allocation": "deduplicate_by_provider_call_id",
                    "candidate": candidate,
                    "decision": candidate.get("decision", "UNRESOLVED"),
                    "operational_status": candidate.get("operational_status", "SCHEMA"),
                    "proof_valid": candidate.get("proof_valid", False),
                    "failure_reasons": candidate.get("failure_reasons", []),
                    "cascade_path": candidate.get("cascade_path"),
                    "evidence_ids": candidate.get("evidence_ids"),
                    "rationale": candidate.get("rationale"),
                    "parse_status": candidate.get("parse_status"),
                    "candidate_latency_ms": candidate.get("candidate_latency_ms"),
                }
                rows.append(row)
    return sorted(rows, key=lambda row: (row["package_id"], row["repeat"], row["method"]))


def verify_candidate_freeze(run_dir: str | Path) -> dict[str, Any]:
    root = Path(run_dir)
    freeze = read_json(root / "candidate_freeze.json")
    if freeze.get("gold_joined") is not False or freeze.get("protocol_version") != PROTOCOL_VERSION:
        raise ValueError("Candidate freeze is missing or has the wrong gold boundary")
    checks = {
        "generation_plan.json": freeze["generation_plan_sha256"],
        "public/packages.json": freeze["public_packages_sha256"],
        "generation_decisions.jsonl": freeze["generation_decisions_sha256"],
        "candidate_rows.jsonl": freeze["candidate_rows_sha256"],
        "generation_freeze.json": freeze["generation_freeze_sha256"],
    }
    mismatches = [name for name, expected in checks.items() if sha256_file(root / name) != expected]
    generation_freeze = read_json(root / "generation_freeze.json")
    if generation_freeze.get("gold_joined") is not False:
        mismatches.append("generation_freeze.gold_joined")
    if sha256_file(root / "public" / "packages.json") != generation_freeze.get("public_packages_sha256"):
        mismatches.append("generation_freeze.public_packages")
    if sha256_file(root / "candidate_units.jsonl") != generation_freeze.get("candidate_units_sha256"):
        mismatches.append("candidate_units.jsonl")
    for call_id, expected in generation_freeze.get("generation_sha256", {}).items():
        path = _generation_path(root, call_id)
        if not path.exists() or sha256_file(path) != expected:
            mismatches.append(f"generation:{call_id}")
    current_code = _code_hashes()
    mismatches.extend(name for name, expected in freeze["implementation_sha256"].items() if current_code.get(name) != expected)
    if mismatches:
        raise ValueError(f"Candidate freeze verification failed: {mismatches}")
    return freeze


def execute(plan: dict[str, Any], run_dir: Path, packages: list[dict[str, Any]], provider: Any) -> dict[str, Any]:
    generations = _generate_all(run_dir, plan, provider)
    units = _candidate_units(plan, packages, generations)
    write_jsonl(run_dir / "candidate_units.jsonl", units)
    generation_hashes = {record["provider_call_id"]: sha256_file(_generation_path(run_dir, record["provider_call_id"])) for record in generations}
    generation_freeze = {
        "protocol_version": PROTOCOL_VERSION,
        "frozen_before_candidate_or_gold": True,
        "gold_joined": False,
        "generation_plan_sha256": sha256_file(run_dir / "generation_plan.json"),
        "public_packages_sha256": sha256_file(run_dir / "public" / "packages.json"),
        "candidate_units_sha256": sha256_file(run_dir / "candidate_units.jsonl"),
        "generation_sha256": generation_hashes,
        "implementation_sha256": _code_hashes(),
        "provider_calls_executed_this_run": sum(not record["cache_hit"] for record in generations),
        "provider_cache_hits": sum(record["cache_hit"] for record in generations),
        "failure_policy": "Provider and parse failures are frozen, never retried for semantic repair",
    }
    write_json(run_dir / "generation_freeze.json", generation_freeze)
    decision_path = run_dir / "generation_decisions.jsonl"
    bridge = subprocess.run(
        ["ruby", str(CODE / "llm_proof_v5_bridge.rb"), str(run_dir / "candidate_units.jsonl"), str(decision_path)],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    write_json(run_dir / "bridge_process.json", {"returncode": bridge.returncode, "stdout": bridge.stdout, "stderr": bridge.stderr, "model_calls": 0})
    if bridge.returncode != 0 or not decision_path.exists():
        raise RuntimeError(f"Public-only Ruby bridge failed: {bridge.stderr[-1000:]}")
    decisions = [json.loads(line) for line in decision_path.read_text().splitlines() if line.strip()]
    rows = _mapped_candidates(run_dir, plan, units, decisions, generations)
    write_jsonl(run_dir / "candidate_rows.jsonl", rows)
    candidate_freeze = {
        "protocol_version": PROTOCOL_VERSION,
        "frozen_before_gold_join": True,
        "gold_joined": False,
        "generation_plan_sha256": sha256_file(run_dir / "generation_plan.json"),
        "public_packages_sha256": sha256_file(run_dir / "public" / "packages.json"),
        "generation_decisions_sha256": sha256_file(decision_path),
        "candidate_rows_sha256": sha256_file(run_dir / "candidate_rows.jsonl"),
        "generation_freeze_sha256": sha256_file(run_dir / "generation_freeze.json"),
        "implementation_sha256": _code_hashes(),
        "candidate_row_count": len(rows),
        "candidate_routing": "Public validity/status only; cascade reuses local generation",
        "real_model_calls": 0 if plan["provider"] == "fake" else None,
    }
    write_json(run_dir / "candidate_freeze.json", candidate_freeze)
    return {
        "candidate_freeze": str(run_dir / "candidate_freeze.json"),
        "candidate_rows": len(rows),
        "provider_calls_executed_this_run": generation_freeze["provider_calls_executed_this_run"],
        "provider_cache_hits": generation_freeze["provider_cache_hits"],
        "gold_joined": False,
    }


def _provider_from_args(args: argparse.Namespace) -> Any:
    assert_real_execution_allowed(args.provider, args.allow_real_model)
    if args.provider == "fake":
        return FakeProvider(args.model, style=args.fake_style)
    if args.provider == "vllm":
        if not args.base_url:
            raise ValueError("vllm requires --base-url")
        return VLLMProvider(args.model, base_url=args.base_url, api_key_env=args.api_key_env, timeout_s=args.timeout_s)
    if not (args.endpoint_id or args.endpoint_url):
        raise ValueError("public_endpoint requires --endpoint-id or --endpoint-url")
    return PublicEndpointProvider(args.model, endpoint_id=args.endpoint_id, endpoint_url=args.endpoint_url, api_key_env=args.api_key_env, timeout_s=args.timeout_s)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-packages", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--provider", choices=["fake", "vllm", "public_endpoint"], default="fake")
    parser.add_argument("--seed", type=int, default=20261124)
    parser.add_argument("--repeats", default="1")
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--split", choices=["development", "rolling_validation", "final_sealed"])
    parser.add_argument("--family-ids", type=Path, help="JSON array or object with family_ids, e.g. frozen GLM 12")
    parser.add_argument("--fake-style", choices=["valid", "failure_cycle"], default="valid")
    parser.add_argument("--allow-real-model", action="store_true")
    parser.add_argument("--base-url")
    parser.add_argument("--endpoint-id")
    parser.add_argument("--endpoint-url")
    parser.add_argument("--api-key-env", default="RUNPOD_API_KEY")
    parser.add_argument("--timeout-s", type=float, default=240.0)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--authorize-final", action="store_true")
    parser.add_argument("--final-freeze", type=Path)
    parser.add_argument("--campaign-root", type=Path, default=Path(__file__).resolve().parent.parent / "15_icml_completion" / "llm_proof")
    args = parser.parse_args()
    if args.split == "final_sealed" and not (args.authorize_final and args.final_freeze and args.final_freeze.exists()):
        raise SystemExit("final_sealed requires --authorize-final and --final-freeze")
    if args.split == "final_sealed":
        from llm_proof_v5_freeze import verify_prior_freeze
        verify_prior_freeze(args.final_freeze, args.campaign_root)
    packages = package_records(args.public_packages)
    family_ids = None
    if args.family_ids:
        subset = read_json(args.family_ids)
        family_ids = set(subset if isinstance(subset, list) else subset["family_ids"])
    selected = select_packages(packages, args.split, family_ids)
    repeats = [int(value) for value in args.repeats.split(",") if value]
    plan = build_generation_plan(selected, model=args.model, provider=args.provider, seed=args.seed, repeats=repeats, max_tokens=args.max_tokens)
    if args.output.exists() and not args.resume:
        raise SystemExit(f"Refusing to reuse an existing run directory without --resume: {args.output}")
    args.output.mkdir(parents=True, exist_ok=args.resume)
    write_json(args.output / "public" / "packages.json", selected)
    plan_path = args.output / "generation_plan.json"
    if plan_path.exists():
        existing = read_json(plan_path)
        if canonical_bytes(existing) != canonical_bytes(plan):
            raise SystemExit("Existing generation plan differs; open a new version instead of overwriting it")
    else:
        write_json(plan_path, plan, overwrite=False)
    if args.plan_only:
        print(json.dumps({"generation_plan": str(plan_path), "planned_calls": len(plan["calls"]), "gold_joined": False}, sort_keys=True))
        return 0
    result = execute(plan, args.output, selected, _provider_from_args(args))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
