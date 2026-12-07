#!/usr/bin/env python3
"""Encode large GLM prompts as ordered, hash-bound user-message fragments."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

FRAGMENT_CHARS = 40_000


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def fragment_prompt(prompt: str) -> list[dict[str, Any]]:
    raw = [prompt[index:index + FRAGMENT_CHARS] for index in range(0, len(prompt), FRAGMENT_CHARS)]
    count = len(raw)
    messages = [{
        "role": "user",
        "content": (
            f"The next {count} user messages are PROMPT_FRAGMENT records for one continuous task. "
            "Treat them as one prompt in exact order, not separate tasks. Do not answer until the final fragment."
        ),
    }]
    for index, fragment in enumerate(raw, start=1):
        messages.append({
            "role": "user",
            "content": (
                f"PROMPT_FRAGMENT {index}/{count}\n"
                f"fragment_sha256={hashlib.sha256(fragment.encode()).hexdigest()}\n"
                "BEGIN_EXACT_FRAGMENT\n" + fragment + "\nEND_EXACT_FRAGMENT"
            ),
        })
    messages.append({
        "role": "user",
        "content": f"All {count} fragments are now present. Reassemble them in order and perform the original task exactly; no other action is requested.",
    })
    return messages


def upgrade(work_root: Path) -> dict[str, Any]:
    records = []
    paths = sorted((work_root / "packages").glob("**/*work.json")) + sorted((work_root / "packages").glob("**/chunk_*.json"))
    for path in paths:
        if "package_work.json" == path.name or "responses" in path.parts:
            continue
        work = json.loads(path.read_text())
        prompt = work["prompt"]
        if (path.parent / "responses" / path.name).exists():
            records.append({"path": str(path), "status": "ALREADY_EXECUTED_UNCHANGED", "prompt_sha256": work["prompt_sha256"]})
            continue
        if len(prompt) <= FRAGMENT_CHARS:
            records.append({"path": str(path), "status": "SMALL_UNCHANGED", "prompt_sha256": work["prompt_sha256"]})
            continue
        before = hashlib.sha256(prompt.encode()).hexdigest()
        if before != work["prompt_sha256"]:
            raise ValueError(f"Prompt identity mismatch: {path}")
        messages = fragment_prompt(prompt)
        work["message_batches"] = messages
        work["transport_encoding"] = "fragmented_user_messages_v1"
        work["message_batch_count"] = len(messages)
        work["message_batches_sha256"] = hashlib.sha256(canonical_json(messages).encode()).hexdigest()
        path.write_text(json.dumps(work, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        records.append({
            "path": str(path), "status": "FRAGMENTED_UNCHANGED_PROMPT",
            "prompt_sha256": before, "message_batch_count": len(messages),
            "message_batches_sha256": work["message_batches_sha256"],
        })
    return {
        "schema_version": "external_v5_glm_fragment_upgrade_v1",
        "fragment_chars": FRAGMENT_CHARS,
        "records": records,
        "prompt_content_changed": False,
        "official_result_visible": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite transport ledger: {args.output}")
    summary = upgrade(args.work_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(json.dumps({"records": len(summary["records"]), "fragmented": sum(record["status"] == "FRAGMENTED_UNCHANGED_PROMPT" for record in summary["records"]), "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
