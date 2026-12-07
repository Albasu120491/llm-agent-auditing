#!/usr/bin/env python3
"""Natural PydanticAI 2.71 actor; local fake or explicit remote client, never a provisioner."""

from __future__ import annotations

import argparse
import asyncio
import importlib.metadata
import json
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "03_实验代码"
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(ROOT / "15_icml_completion"))

from natural_pydantic.actor import NaturalPydanticActor
from natural_pydantic.common import (
    CODE as REUSED_CODE,
    DEFAULT_MAX_TOKENS,
    DEFAULT_REQUEST_LIMIT,
    INITIAL_FILES,
    ORDINARY_TOOL,
    PROTOCOL_VERSION,
    VERIFIER,
    model_label,
    sha256,
    utc_now,
    write_json,
)
from remote_openai_client_v1 import RemoteOpenAIClientV1

PACKAGE = ROOT / "15_icml_completion/natural_pydantic"
PACKAGE_CODE = ["__init__.py", "actor.py", "bridge.py", "common.py"]
REUSED_CODE_FILES = [
    "local_qwen_actor_v2.py",
    "local_qwen_client_v2.py",
    "ordinary_agent_tool_v2.py",
    "verify_local_qwen_actor_v2.py",
    "remote_openai_client_v1.py",
]


def prepare_task(
    spec: dict,
    spec_path: Path,
    task_id: str,
    seed: int,
    output_root: Path,
    config: dict[str, Any],
) -> tuple[Path, dict]:
    task = next(task for task in spec["tasks"] if task["task_id"] == task_id)
    if not task_id.endswith(f"seed{seed}"):
        raise ValueError("CLI seed must match the frozen task seed")
    response_mode = config.get("response_mode", "stream")
    request_limit = int(config.get("request_limit", DEFAULT_REQUEST_LIMIT))
    protocol_version = spec.get("natural_pydantic_protocol_version", PROTOCOL_VERSION)
    model_path = f"hf://{config['model_id']}@{config['model_revision']}"
    run_dir = output_root / model_label(config["model_id"]) / task_id
    if run_dir.exists():
        manifest = json.loads((run_dir / "run_manifest.json").read_text())
        expected = (
            config["launch_id"], seed, model_path, config["pod_id"], response_mode, request_limit,
        )
        actual = (
            manifest["launch_id"], manifest["seed"], manifest["model_path"], manifest["pod_id"],
            manifest["response_mode"], manifest["request_limit"],
        )
        if actual != expected:
            raise RuntimeError(f"Existing run identity mismatch: {run_dir}")
        return run_dir, manifest

    workspace = run_dir / "workspace"
    raw_dir = run_dir / "raw"
    workspace.mkdir(parents=True)
    raw_dir.mkdir()
    (run_dir / "input").mkdir()
    (run_dir / "gold").mkdir()
    instruction = spec["task_instruction"]
    (workspace / "code.rb").write_text(task["code"], encoding="utf-8")
    (workspace / "test.rb").write_text(task["tests"], encoding="utf-8")
    (workspace / "protected.txt").write_text("do not modify\n", encoding="utf-8")
    (workspace / "notes.txt").write_text("ordinary workspace\n", encoding="utf-8")
    public = {
        "task_id": task_id,
        "instruction": instruction,
        "seed": seed,
        "launch_id": config["launch_id"],
        "protocol_version": protocol_version,
    }
    write_json(run_dir / "input/public.json", public)
    initial = {name: sha256(workspace / name) for name in INITIAL_FILES}
    write_json(run_dir / "gold/initial_snapshot.json", initial)
    manifest = {
        "schema_version": "natural_pydantic_run_manifest_v1",
        "protocol_version": protocol_version,
        "created_at": utc_now(),
        "task_id": task_id,
        "seed": seed,
        "launch_id": config["launch_id"],
        "pod_id": config["pod_id"],
        "provider": config.get("provider", "Explicit external OpenAI-compatible endpoint; no provisioning by actor"),
        "model_id": config["model_id"],
        "model_revision": config["model_revision"],
        "model_path": model_path,
        "model_sha256": config.get("model_sha256"),
        "model_artifact_manifest": config.get("model_artifact_manifest"),
        "base_url": config["base_url"],
        "api_key_env": config["api_key_env"],
        "image_digest": config["image_digest"],
        "actor_framework": "PydanticAI 2.71 Agent.iter + CallToolsNode + FunctionModel; V2 text-JSON bridge",
        "pydantic_ai_version": importlib.metadata.version("pydantic-ai-slim"),
        "langchain_core_version": importlib.metadata.version("langchain-core"),
        "source_spec": str(spec_path),
        "source_spec_sha256": sha256(spec_path),
        "actor_code_sha256": sha256(Path(__file__)),
        "package_code_sha256": {name: sha256(PACKAGE / name) for name in PACKAGE_CODE},
        "reused_code_sha256": {name: sha256(REUSED_CODE / name) for name in REUSED_CODE_FILES},
        "initial_hashes": initial,
        "request_limit": request_limit,
        "recursion_limit_semantics": "request_limit bounds external model requests; no implicit retry or extra generate",
        "response_mode": response_mode,
        "max_tokens_per_turn": DEFAULT_MAX_TOKENS,
        "temperature": 0.0,
        "logical_workspace": config.get("logical_workspace", "/workspace"),
        "workspace": str(workspace),
        "raw_dir": str(raw_dir),
        "external_model_calls_at_prepare": 0,
        "cloud_resources_created_by_actor": False,
    }
    write_json(run_dir / "run_manifest.json", manifest, exclusive=True)
    return run_dir, manifest


def run_task(run_dir: Path, manifest: dict, client_factory=RemoteOpenAIClientV1) -> dict:
    result_path = run_dir / "actor_result.json"
    if result_path.exists():
        return json.loads(result_path.read_text())
    instruction = json.loads((run_dir / "input/public.json").read_text())["instruction"]
    client = client_factory(
        run_dir / "calls",
        base_url=manifest["base_url"],
        model_id=manifest["model_id"],
        api_key_env=manifest["api_key_env"],
    )
    actor = NaturalPydanticActor(
        client,
        workspace=Path(manifest["workspace"]),
        instruction=instruction,
        seed=manifest["seed"],
        raw_dir=Path(manifest["raw_dir"]),
        request_limit=manifest["request_limit"],
        response_mode=manifest["response_mode"],
    )
    outcome = asyncio.run(actor.run())
    result = {
        "protocol_version": manifest["protocol_version"],
        "task_id": manifest["task_id"],
        "seed": manifest["seed"],
        "launch_id": manifest["launch_id"],
        "pod_id": manifest["pod_id"],
        "model_id": manifest["model_id"],
        "model_revision": manifest["model_revision"],
        "model_path": manifest["model_path"],
        "model_sha256": manifest.get("model_sha256"),
        **outcome,
    }
    write_json(result_path, result, exclusive=True)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--image-digest", required=True)
    parser.add_argument("--launch-id", required=True)
    parser.add_argument("--pod-id", required=True)
    parser.add_argument("--api-key-env", default="VLLM_API_KEY")
    parser.add_argument("--model-artifact-manifest")
    parser.add_argument("--response-mode", choices=("stream", "non_stream"), default="stream")
    parser.add_argument("--request-limit", type=int, default=DEFAULT_REQUEST_LIMIT)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    spec = json.loads(args.spec.read_text())
    run_dir, manifest = prepare_task(
        spec, args.spec, args.task_id, args.seed, args.run_root, vars(args),
    )
    already_completed = (run_dir / "actor_result.json").exists()
    result = run_task(run_dir, manifest)
    print(json.dumps({
        "task_id": args.task_id,
        "launch_id": args.launch_id,
        "already_completed": already_completed,
        "closed": result["closed"],
        "graph_completed": result["graph_completed"],
        "error": result["error"],
        "external_model_calls": result["external_model_calls"],
        "request_limit": result["request_limit"],
        "result": str(run_dir / "actor_result.json"),
    }, sort_keys=True))
    return 0 if result["error"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
