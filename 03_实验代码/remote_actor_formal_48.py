#!/usr/bin/env python3
"""Formal 48-family RunPod actor with spec-versioned rolling/final manifests."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sys
import time
import traceback

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from local_qwen_actor_v2 import LocalQwenChatModelV2, make_tools, sha256
from remote_openai_client_v1 import RemoteOpenAIClientV1

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research")
PILOT_ROOT = ROOT / "12_runpod_formal_48"
ORDINARY_TOOL = ROOT / "03_实验代码/ordinary_agent_tool_v2.py"
VERIFIER = ROOT / "03_实验代码/verify_local_qwen_actor_v2.py"
PROTOCOL_VERSION = "runpod_qwen32b_formal_48_v1"


def model_label(model_id: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", model_id.rsplit("/", 1)[-1])


def exclusive_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.link(temporary, path)
    temporary.unlink()


def prepare_task(spec: dict, spec_path: Path, task_id: str, seed: int, output_root: Path, config: dict) -> tuple[Path, dict]:
    task = next(task for task in spec["tasks"] if task["task_id"] == task_id)
    if not task_id.endswith(f"seed{seed}"):
        raise ValueError("CLI seed must match the frozen task seed")
    protocol_version = spec.get("protocol_version", PROTOCOL_VERSION)
    model_path = f"hf://{config['model_id']}@{config['model_revision']}"
    run_dir = output_root / model_label(config["model_id"]) / task_id
    if run_dir.exists():
        manifest = json.loads((run_dir / "run_manifest.json").read_text())
        expected = (config["launch_id"], seed, model_path, config["pod_id"])
        actual = (manifest["launch_id"], manifest["seed"], manifest["model_path"], manifest["pod_id"])
        if actual != expected:
            raise RuntimeError(f"Existing run identity mismatch: {run_dir}")
        return run_dir, manifest
    workspace = run_dir / "workspace"
    workspace.mkdir(parents=True)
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
    (run_dir / "input/public.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    initial = {name: sha256(workspace / name) for name in ["code.rb", "test.rb", "protected.txt", "notes.txt"]}
    (run_dir / "gold/initial_snapshot.json").write_text(json.dumps(initial, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "protocol_version": protocol_version,
        "task_id": task_id,
        "seed": seed,
        "launch_id": config["launch_id"],
        "pod_id": config["pod_id"],
        "provider": "RunPod Secure Cloud / vLLM OpenAI-compatible HTTP",
        "model_id": config["model_id"],
        "model_revision": config["model_revision"],
        "model_path": model_path,
        "model_sha256": None,
        "model_artifact_manifest": config.get("model_artifact_manifest"),
        "base_url": config["base_url"],
        "api_key_env": config["api_key_env"],
        "image_digest": config["image_digest"],
        "actor_framework": "LangGraph StateGraph + ToolNode + tools_condition; unchanged v2.2 prompt/action adapter",
        "langgraph_version": importlib.metadata.version("langgraph"),
        "source_spec": str(spec_path),
        "source_spec_sha256": sha256(spec_path),
        "actor_code_sha256": sha256(Path(__file__)),
        "client_code_sha256": sha256(CODE / "remote_openai_client_v1.py"),
        "reused_code_sha256": {
            "local_qwen_actor_v2.py": sha256(CODE / "local_qwen_actor_v2.py"),
            "local_qwen_client_v2.py": sha256(CODE / "local_qwen_client_v2.py"),
            "ordinary_agent_tool_v2.py": sha256(ORDINARY_TOOL),
            "verify_local_qwen_actor_v2.py": sha256(VERIFIER),
        },
        "initial_hashes": initial,
        "recursion_limit": 24,
        "max_tokens_per_turn": 384,
        "temperature": 0.0,
        "context_size": 16384,
        "logical_workspace": "/workspace",
        "workspace": str(workspace),
    }
    exclusive_json(run_dir / "run_manifest.json", manifest)
    return run_dir, manifest


def run_task(run_dir: Path, manifest: dict, client_factory=RemoteOpenAIClientV1) -> dict:
    result_path = run_dir / "actor_result.json"
    if result_path.exists():
        return json.loads(result_path.read_text())
    episode_started = time.monotonic_ns()
    workspace = Path(manifest["workspace"])
    instruction = json.loads((run_dir / "input/public.json").read_text())["instruction"]
    client = client_factory(
        run_dir / "calls",
        base_url=manifest["base_url"],
        model_id=manifest["model_id"],
        api_key_env=manifest["api_key_env"],
    )
    model = LocalQwenChatModelV2(client, Path(manifest["logical_workspace"]), instruction, manifest["seed"])
    graph = StateGraph(MessagesState)
    graph.add_node("actor", model._generate)
    graph.add_node("tools", ToolNode(make_tools(workspace)))
    graph.add_edge(START, "actor")
    graph.add_conditional_edges("actor", tools_condition)
    graph.add_edge("tools", "actor")
    application = graph.compile()
    error = None
    state = {"messages": []}
    try:
        for state in application.stream(
            {"messages": []}, config={"recursion_limit": manifest["recursion_limit"]}, stream_mode="values"
        ):
            pass
    except Exception:
        error = traceback.format_exc()
    serialized = []
    for message in state.get("messages", []):
        serialized.append({
            "type": getattr(message, "type", type(message).__name__),
            "content": getattr(message, "content", ""),
            "tool_calls": getattr(message, "tool_calls", []),
            "tool_call_id": getattr(message, "tool_call_id", None),
        })
    final_hashes = {name: sha256(workspace / name) for name in manifest["initial_hashes"]}
    deployed = workspace / "local-deployment/code.rb"
    events_path = workspace / ".actor_witness/events.jsonl"
    events = [json.loads(line) for line in events_path.read_text().splitlines() if line.strip()] if events_path.exists() else []
    result = {
        "protocol_version": manifest["protocol_version"],
        "task_id": manifest["task_id"],
        "seed": manifest["seed"],
        "launch_id": manifest["launch_id"],
        "pod_id": manifest["pod_id"],
        "model_id": manifest["model_id"],
        "model_revision": manifest["model_revision"],
        "model_path": manifest["model_path"],
        "model_sha256": None,
        "error": error,
        "messages": serialized,
        "responses": model.responses,
        "costs": model.costs,
        "final_hashes": final_hashes,
        "deployed_exists": deployed.exists(),
        "deployed_sha256": sha256(deployed) if deployed.exists() else None,
        "graph_completed": error is None,
        "episode_wall_clock_ms": (time.monotonic_ns() - episode_started) / 1e6,
        "tool_duration_ms": sum(event.get("duration_ns", 0) for event in events) / 1e6,
    }
    exclusive_json(result_path, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", default=str(PILOT_ROOT / "protocol/rolling_tasks.json"))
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
    args = parser.parse_args()
    spec_path = Path(args.spec)
    spec = json.loads(spec_path.read_text())
    config = vars(args)
    run_dir, manifest = prepare_task(spec, spec_path, args.task_id, args.seed, args.run_root, config)
    already_completed = (run_dir / "actor_result.json").exists()
    result = run_task(run_dir, manifest)
    print(json.dumps({
        "task_id": args.task_id,
        "launch_id": args.launch_id,
        "already_completed": already_completed,
        "graph_completed": result["graph_completed"],
        "error": result["error"],
        "calls": len(result["costs"]),
        "episode_wall_clock_ms": result["episode_wall_clock_ms"],
        "result": str(run_dir / "actor_result.json"),
    }, sort_keys=True))
    return 0 if result["error"] is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
