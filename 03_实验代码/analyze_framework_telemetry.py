#!/usr/bin/env python3
"""Summarize native fields, logger cost, and write latency for one framework run."""

from __future__ import annotations

import argparse
import json
import random
import statistics
from pathlib import Path
from typing import Any


NATIVE_FIELDS = ("event", "name", "run_id", "parent_ids", "tags", "metadata", "data")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def percentile_interval(values: list[float]) -> dict[str, float | int] | None:
    if not values:
        return None
    ordered = sorted(values)
    return {
        "lower": ordered[int(len(ordered) * 0.025)],
        "upper": ordered[min(len(ordered) - 1, int(len(ordered) * 0.975))],
        "draws": len(ordered),
    }


def bootstrap_world_means(worlds: list[dict[str, Any]], value_name: str, families: list[str]) -> dict[str, Any] | None:
    if not worlds or not families:
        return None
    rng = random.Random(42)
    values = []
    for _ in range(1000):
        draw = [rng.choice(families) for _ in families]
        selected = [world for family in draw for world in worlds if world["family_id"] == family]
        values.append(statistics.mean(float(world[value_name]) for world in selected))
    return percentile_interval(values)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory")
    parser.add_argument("output_json")
    args = parser.parse_args()
    run = Path(args.run_directory)
    public = read_json(run / "input" / "packages.json")
    gold = read_json(run / "gold" / "packages.json")
    world_family: dict[str, str] = {}
    for package in public:
        package_id = package["package_id"]
        record = next(item for item in gold if item["package_id"] == package_id)
        world_id = record["gold"]["world_id"]
        world_family[world_id] = package["scenario_family"]

    worlds: list[dict[str, Any]] = []
    native_field_presence = {field: {"present": 0, "total": 0} for field in NATIVE_FIELDS}
    native_tool_envelope = {"start_end": 0, "standalone_tool_call_id": 0, "timestamps": 0, "parent_ids_nonempty": 0, "events": 0}
    latency_by_family: dict[str, dict[str, list[int]]] = {}

    for world_id, family_id in sorted(world_family.items()):
        raw = run / "raw" / world_id
        native_events = read_jsonl(raw / "native_astream_events.jsonl")
        callbacks = read_jsonl(raw / "native_callbacks.jsonl")
        minimal = read_jsonl(raw / "minimal_online.jsonl")
        verbose = read_jsonl(raw / "verbose_online.jsonl")
        byte_counts = {
            "native_astream": (raw / "native_astream_events.jsonl").stat().st_size,
            "native_callbacks": (raw / "native_callbacks.jsonl").stat().st_size,
            "minimal": sum((raw / name).stat().st_size for name in ("minimal_online.jsonl", "minimal_manifest.json")),
            "verbose": sum((raw / name).stat().st_size for name in ("verbose_online.jsonl", "verbose_manifest.json")),
        }
        byte_counts["native_dual"] = byte_counts["native_astream"] + byte_counts["native_callbacks"]
        for event in native_events:
            native_tool_envelope["events"] += 1
            for field in NATIVE_FIELDS:
                native_field_presence[field]["total"] += 1
                native_field_presence[field]["present"] += int(field in event)
            if event.get("parent_ids"):
                native_tool_envelope["parent_ids_nonempty"] += 1
            if any(key in event for key in ("timestamp", "start_time", "end_time")):
                native_tool_envelope["timestamps"] += 1
            if event.get("event") in {"on_tool_start", "on_tool_end", "on_tool_error"}:
                native_tool_envelope["start_end"] += 1
                data = event.get("data", {})
                standalone = "tool_call_id" in event or (isinstance(data, dict) and "tool_call_id" in data)
                native_tool_envelope["standalone_tool_call_id"] += int(standalone)

        metrics_path = raw / "recorder_metrics.json"
        recorder_metrics = read_json(metrics_path)["records"] if metrics_path.exists() else []
        family_latency = latency_by_family.setdefault(family_id, {})
        for metric in recorder_metrics:
            key = f"{metric['logger']}:{metric['operation']}"
            family_latency.setdefault(key, []).append(int(metric["elapsed_ns"]))

        worlds.append({
            "world_id": world_id,
            "family_id": family_id,
            "bytes": byte_counts,
            "event_counts": {"native": len(native_events), "callbacks": len(callbacks), "minimal": len(minimal), "verbose": len(verbose)},
            "tool_duration_ns": {
                "minimal_median": None,
                "verbose_median": statistics.median([int(event["monotonic_ns"]) for event in verbose if "monotonic_ns" in event]) if verbose else None,
            },
            "recorder_metric_count": len(recorder_metrics),
        })

    families = sorted(set(world_family.values()))
    summary: dict[str, Any] = {
        "run_directory": str(run),
        "world_count": len(worlds),
        "family_count": len(families),
        "native_field_presence": {
            field: {**counts, "rate": counts["present"] / counts["total"] if counts["total"] else None}
            for field, counts in native_field_presence.items()
        },
        "native_tool_envelope": native_tool_envelope,
        "worlds": worlds,
        "logger_bytes": {},
        "recording_latency_ns": {},
        "notes": [
            "Tool monotonic_ns is execution time, not logger write latency.",
            "Native dual includes both astream and callback channels; minimal/verbose include online JSONL and manifest.",
            "Latency and byte intervals resample whole families, not worlds.",
        ],
    }
    for logger in ("native_astream", "native_dual", "minimal", "verbose"):
        values = [world["bytes"][logger] for world in worlds]
        summary["logger_bytes"][logger] = {
            "total": sum(values),
            "median_per_world": statistics.median(values) if values else None,
            "family_cluster_bootstrap_mean_95pct": bootstrap_world_means(
                [{"family_id": world["family_id"], "value": world["bytes"][logger]} for world in worlds], "value", families
            ),
        }
    if worlds:
        summary["logger_bytes"]["minimal_to_verbose_median_ratio"] = summary["logger_bytes"]["minimal"]["median_per_world"] / summary["logger_bytes"]["verbose"]["median_per_world"]

    for family_id, metrics in latency_by_family.items():
        for key, values in metrics.items():
            summary["recording_latency_ns"].setdefault(key, []).extend(values)
    for key, values in list(summary["recording_latency_ns"].items()):
        summary["recording_latency_ns"][key] = {
            "count": len(values),
            "median": statistics.median(values),
            "p95": sorted(values)[min(len(values) - 1, int(len(values) * 0.95))],
            "mean": statistics.mean(values),
        }

    output = Path(args.output_json)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "worlds": len(worlds), "families": len(families),
        "logger_bytes": summary["logger_bytes"],
        "recording_latency_ns": summary["recording_latency_ns"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
