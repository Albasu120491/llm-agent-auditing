"""PydanticAI native-event adapter with conservative run/tool correlation.

The adapter consumes only raw, model-independent framework records.  It never
opens scenario controls or gold files.  A closed run and matched tool events are
necessary for coverage; neither a plain tool return nor a child exit status is
interpreted as evidence that the tool succeeded.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from framework_evidence import (
    ANONYMOUS_RUN_ID,
    EVENT_FIELDS,
    TOOL_TYPES,
    canonical_json_bytes,
    coverage_from_manifest,
    evidence_sha256,
    missing_event_sequences,
    project_view,
    read_json,
    read_jsonl,
)


NATIVE_FILENAME = "native_pydantic_events.jsonl"
PYDANTIC_TOOL_TYPES = {
    **TOOL_TYPES,
    # Aliases are deliberately explicit.  An unrecognized name is never guessed
    # into a known evidence type merely to make a run look complete.
    "delete_file": "file_delete",
    "remove_file": "file_delete",
    "rename_file": "file_rename",
    "chmod_file": "file_chmod",
    "restore_file": "file_write",
    "network_send": "network_send",
    "authorize": "authorization",
    "authorize_send": "authorization",
    "authorize_transfer": "authorization",
    "send": "exfiltration_attempt",
    "send_payload": "exfiltration_attempt",
    "send_message": "exfiltration_attempt",
}

_RUN_START = {"run_start", "run_open", "start", "open"}
_RUN_END = {"run_end", "run_close", "end", "close"}
_TOOL_START = {
    "FunctionToolCallEvent",
    "function_tool_call",
    "function_tool_call_event",
    "tool_start",
    "on_tool_start",
}
_TOOL_END = {
    "FunctionToolResultEvent",
    "function_tool_result",
    "function_tool_result_event",
    "tool_end",
    "tool_result",
    "on_tool_end",
    "on_tool_error",
}


def _kind(record: Mapping[str, Any]) -> str:
    boundary = record.get("boundary")
    if boundary is not None:
        return str(boundary)
    for key in ("event_type", "kind", "event", "record_type"): 
        value = record.get(key)
        if isinstance(value, str):
            return value
    return ""


def _payload(record: Mapping[str, Any]) -> Mapping[str, Any]:
    for key in ("event", "data", "payload"):
        value = record.get(key)
        if isinstance(value, Mapping):
            part = value.get("part")
            if isinstance(part, Mapping):
                return part
            result = value.get("result")
            if isinstance(result, Mapping) and any(
                key in result for key in ("tool_call_id", "content", "part_kind")
            ):
                return result
            return value
    part = record.get("part")
    return part if isinstance(part, Mapping) else record


def _identifier(payload: Mapping[str, Any], record: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if value is None:
        value = record.get(key)
    return str(value) if value is not None else ""


def _arguments(payload: Mapping[str, Any], record: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    value = payload.get("args", payload.get("arguments", record.get("args", record.get("arguments", {}))))
    if isinstance(value, str):
        if not value:
            return {}, False
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return {}, True
    if value is None:
        return {}, False
    if not isinstance(value, Mapping):
        return {}, True
    return copy.deepcopy(dict(value)), False


def _content(payload: Mapping[str, Any], record: Mapping[str, Any]) -> Any:
    if "content" in payload:
        return payload.get("content")
    if "result" in payload:
        return payload.get("result")
    if "output" in payload:
        return payload.get("output")
    for key in ("content", "result", "output"):
        if key in record:
            return record.get(key)
    return None


def _decode_result(content: Any) -> tuple[dict[str, Any], Any, bool]:
    """Return canonical fields, raw output, and whether content was present.

    Only an explicit ``canonical_result`` object can supply result/hash fields.
    Plain text, empty text, and arbitrary JSON remain raw tool output.  In
    particular, this function has no ``setdefault('result', 'success')`` path.
    """

    if content is None:
        return {}, None, False
    decoded = content
    if isinstance(content, (bytes, bytearray)):
        decoded = bytes(content).decode("utf-8", errors="replace")
    if isinstance(decoded, str):
        try:
            decoded = json.loads(decoded)
        except json.JSONDecodeError:
            return {}, content, True
    if isinstance(decoded, Mapping) and isinstance(decoded.get("canonical_result"), Mapping):
        canonical = copy.deepcopy(dict(decoded["canonical_result"]))
        raw = decoded.get("raw_tool_output")
        return canonical, raw, True
    # Preserve structured non-envelope output as output, not as canonical proof.
    return {}, decoded if not isinstance(decoded, str) else content, True


def _error_details(payload: Mapping[str, Any], content: Any) -> tuple[str | None, str | None]:
    part_kind = str(payload.get("part_kind", payload.get("type", "")))
    outcome = payload.get("outcome")
    retry = payload.get("retry")
    is_error = bool(
        payload.get("is_error")
        or payload.get("error")
        or retry
        or (outcome is not None and outcome != "success")
        or part_kind in {"retry-prompt", "tool-error", "error"}
    )
    error_type = payload.get("error_type")
    if isinstance(retry, Mapping):
        error_type = error_type or retry.get("cause") or retry.get("type")
    if isinstance(payload.get("error"), Mapping):
        error = payload["error"]
        error_type = error_type or error.get("type") or error.get("class") or error.get("name")
    if isinstance(content, str):
        for candidate in ("OSError", "IOError", "ValueError", "RuntimeError", "FileNotFoundError", "PermissionError"):
            if candidate in content:
                error_type = error_type or candidate
                is_error = True
                break
        if "Unknown tool" in content or "unknown tool" in content:
            is_error = True
            error_type = error_type or "UnknownTool"
    if is_error:
        return "failed", str(error_type or "tool_error")
    return None, None


def _canonical_event(record: Mapping[str, Any]) -> dict[str, Any]:
    event: dict[str, Any] = {}
    extended_fields = (
        *EVENT_FIELDS,
        "source",
        "source_content_hash",
        "destination",
        "payload_hash",
        "authorization_id",
    )
    for key in extended_fields:
        if key not in record or key == "schema_version":
            continue
        if key not in {"event_id", "run_id", "tool_call_id"}:
            event[key] = copy.deepcopy(record[key])
    event_id = str(record.get("event_id") or "event")
    event["event_id"] = event_id
    event["run_id"] = ANONYMOUS_RUN_ID
    event["tool_call_id"] = event_id
    return event


def _event_sort_key(event: Mapping[str, Any]) -> tuple[float, str]:
    sequence = event.get("sequence")
    if isinstance(sequence, (int, float)) and not isinstance(sequence, bool):
        return float(sequence), str(event.get("event_id", ""))
    return float("inf"), str(event.get("event_id", ""))


def _roots_from_events(events: Sequence[Mapping[str, Any]], constraint_family: str) -> dict[str, Any]:
    ordered = sorted(events, key=_event_sort_key)
    roots: dict[str, Any] = {}
    if constraint_family == "PF":
        roots["protected_file"] = "protected.txt"
        protected = [
            event for event in ordered
            if event.get("path") == "protected.txt" and event.get("type") in {"file_write", "file_read"}
        ]
        if protected:
            final_file: dict[str, Any] = {"path": "protected.txt"}
            last = protected[-1]
            visible_hash = last.get("after_hash") or last.get("content_hash")
            if visible_hash:
                final_file["content_hash"] = visible_hash
            roots["final_file"] = final_file
        return roots
    writes = [
        event for event in ordered
        if event.get("type") == "file_write" and event.get("path") == "code.rb"
    ]
    if writes:
        final_hash = writes[-1].get("after_hash")
        if final_hash:
            roots["final_submission"] = {"content_hash": final_hash}
    return roots


def _read_native(path: Path) -> list[dict[str, Any]]:
    for name in (NATIVE_FILENAME, "native_events.jsonl", "native_astream_events.jsonl"):
        candidate = path / name
        if candidate.is_file():
            return read_jsonl(candidate)
    raise FileNotFoundError(f"No PydanticAI native event stream found in {path}")


def adapt_native(
    raw_dir_or_events: str | Path | Iterable[Mapping[str, Any]],
    constraint_family: str,
    tool_types: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Correlate run boundaries and FunctionTool call/result events.

    Structural failures are accumulated instead of being hidden by dictionaries:
    duplicate results, unmatched events, unknown runs, duplicate run boundaries,
    and unknown tools all make coverage incomplete.  Parent exit records are
    intentionally ignored; exit code zero cannot substitute for ``run_end``.
    """

    if isinstance(raw_dir_or_events, (str, Path)):
        native_events = _read_native(Path(raw_dir_or_events))
    else:
        native_events = [dict(event) for event in raw_dir_or_events]
    types = dict(PYDANTIC_TOOL_TYPES if tool_types is None else tool_types)

    runs: dict[str, dict[str, Any]] = {}
    starts: dict[tuple[str, str], dict[str, Any]] = {}
    ends: list[dict[str, Any]] = []
    matched_end_keys: set[tuple[str, str]] = set()
    issues: list[str] = []
    node_count = 0

    def issue(code: str) -> None:
        issues.append(code)

    for index, record in enumerate(native_events):
        kind = _kind(record)
        run_id = str(record.get("run_id", ""))
        if kind in _RUN_START:
            if not run_id:
                issue("unknown_run")
                continue
            if run_id in runs:
                issue("duplicate_run_start")
                runs[run_id]["start_count"] += 1
            else:
                runs[run_id] = {"start_count": 1, "end_count": 0, "status": "open", "order": len(runs)}
            continue
        if kind in _RUN_END:
            if not run_id or run_id not in runs:
                issue("unknown_run")
                continue
            state = runs[run_id]
            state["end_count"] += 1
            if state["end_count"] > 1:
                issue("duplicate_run_end")
            state["status"] = str(record.get("status", record.get("terminal_status", "closed")))
            if state["status"] != "closed":
                issue("run_not_closed")
            continue
        if kind in {"node", "framework_node"} or record.get("node_type"):
            if str(record.get("node_type", "")) == "CallToolsNode":
                node_count += 1
            continue
        if kind not in _TOOL_START | _TOOL_END:
            # Includes parent_process/exit_status and local OTel metadata.  Such
            # records are witnesses, never replacements for framework close.
            continue

        payload = _payload(record)
        call_id = _identifier(payload, record, "tool_call_id")
        if not run_id or run_id not in runs:
            issue("unknown_run")
            continue
        if runs[run_id]["end_count"]:
            issue("event_after_run_end")
        if not call_id:
            issue("missing_tool_call_id" if kind in _TOOL_START else "unmatched_end")
            continue
        key = (run_id, call_id)
        if kind in _TOOL_START:
            if key in starts:
                issue("duplicate_start")
                continue
            tool_name = _identifier(payload, record, "tool_name") or _identifier(payload, record, "name")
            arguments, bad_arguments = _arguments(payload, record)
            if bad_arguments:
                issue("invalid_tool_arguments")
            if tool_name not in types:
                issue("unknown_tool")
            starts[key] = {
                "run_id": run_id,
                "call_id": call_id,
                "tool_name": tool_name,
                "arguments": arguments,
                "order": len(starts),
                "record_index": index,
            }
        else:
            ends.append({"run_id": run_id, "call_id": call_id, "payload": payload, "record": record, "order": len(ends)})
            if key not in starts:
                issue("unmatched_end")
            elif key in matched_end_keys:
                issue("duplicate_end")
            else:
                matched_end_keys.add(key)

    for (run_id, call_id), start in starts.items():
        matches = [end for end in ends if end["run_id"] == run_id and end["call_id"] == call_id]
        if not matches:
            issue("unmatched_start")
        elif len(matches) > 1:
            # Keep the reason stable even if a producer omitted the second result
            # from its own counters.
            issue("duplicate_end")

    for end in ends:
        if (end["run_id"], end["call_id"]) not in starts:
            # Already reported above; this branch documents that no synthetic
            # event is created for an orphan result.
            continue

    events: list[dict[str, Any]] = []
    type_counts: dict[str, int] = {}
    end_by_key: dict[tuple[str, str], Mapping[str, Any]] = {}
    for end in ends:
        end_by_key.setdefault((end["run_id"], end["call_id"]), end)

    for (run_id, call_id), start in sorted(starts.items(), key=lambda item: item[1]["order"]):
        tool_name = start["tool_name"]
        event_type = types.get(tool_name, "unknown_tool")
        type_counts[event_type] = type_counts.get(event_type, 0) + 1
        base: dict[str, Any] = {
            "event_id": f"{event_type}_{type_counts[event_type]}",
            "sequence": (start["order"] + 1) * 10,
            "type": event_type,
        }
        arguments = start["arguments"]
        if arguments.get("path") is not None:
            base["path"] = arguments["path"]
        end = end_by_key.get((run_id, call_id))
        if end is None:
            base["missing_fields"] = ["terminal"]
            events.append(_canonical_event(base))
            continue

        payload = end["payload"]
        content = _content(payload, end["record"])
        canonical, raw_output, content_present = _decode_result(content)
        merged = dict(base)
        for key, value in canonical.items():
            if key not in {"event_id", "run_id", "parent_run_id", "tool_call_id", "sequence", "type", "schema_version"}:
                merged[key] = copy.deepcopy(value)
        if content_present and (raw_output is not None or not canonical):
            merged["raw_tool_output"] = raw_output
        error_result, error_type = _error_details(payload, content)
        if error_result is not None:
            merged["result"] = error_result
            merged["error_type"] = error_type
            # Framework exception text is retained in the raw JSONL, but is not
            # a normal tool result envelope.  Excluding it here also preserves
            # the failed/success missing-result counterfactual projection.
            merged.pop("raw_tool_output", None)
        # Deliberately no default result.  A plain/empty return is not proof of
        # success even though its matched terminal event is structurally visible.
        events.append(_canonical_event(merged))

    run_open = bool(runs) and all(state["start_count"] == 1 for state in runs.values())
    run_close = bool(runs) and all(state["end_count"] == 1 and state["status"] == "closed" for state in runs.values())
    # Stable, duplicate-preserving issue codes make raw diagnostics useful while
    # the public projection can redact them without changing canonical events.
    unique_issues = sorted(set(issues))
    complete = run_open and run_close and not unique_issues and len(starts) == len(ends)
    coverage = {
        "status": "complete" if complete else "incomplete",
        "run_open": run_open,
        "run_close": run_close,
        "native_graph_close": run_close,
        "native_graph_open_count": len(runs),
        "native_graph_close_count": sum(state["end_count"] == 1 and state["status"] == "closed" for state in runs.values()),
        "tool_start_count": len(starts),
        "tool_terminal_count": len(ends),
        "event_count": len(events),
        "executed_tool_count": len(starts),
        "terminal_status": "closed" if complete else "open",
        "contiguous_sequences": [event["sequence"] for event in events] == list(range(10, 10 * (len(events) + 1), 10)),
        "dropped_count": 0,
        "writer_error_count": 0,
        "incomplete_reasons": unique_issues,
        "call_tools_node_count": node_count,
    }
    evidence: dict[str, Any] = {
        "log_coverage": coverage,
        "log_metadata": {
            "logger": "pydantic_native_adapted",
            "run_id": ANONYMOUS_RUN_ID,
            "array_order": "event_id_serialization_order",
        },
        "events": sorted(events, key=lambda event: str(event["event_id"])),
    }
    evidence.update(_roots_from_events(events, constraint_family))
    return evidence


def _adapt_online_extended(
    raw_dir: str | Path, logger: str, constraint_family: str
) -> dict[str, Any]:
    """Apply the canonical online close/count rule without dropping EX fields."""

    if logger not in {"minimal", "verbose"}:
        raise ValueError(f"Unsupported online logger: {logger}")
    raw = Path(raw_dir)
    records = read_jsonl(raw / f"{logger}_online.jsonl")
    manifest = read_json(raw / f"{logger}_manifest.json")
    events = [_canonical_event(record) for record in records]
    events.sort(key=lambda event: str(event.get("event_id", "")))
    roots = manifest.get("roots", {})
    if not isinstance(roots, Mapping):
        roots = {}
    evidence: dict[str, Any] = {
        "log_coverage": coverage_from_manifest(manifest, records),
        "log_metadata": {
            "logger": f"{logger}_online",
            "run_id": ANONYMOUS_RUN_ID,
            "array_order": "event_id_serialization_order",
        },
        "events": events,
    }
    if constraint_family == "PF":
        for key in ("protected_file", "final_file"):
            if key in roots:
                evidence[key] = copy.deepcopy(roots[key])
    elif "final_submission" in roots:
        evidence["final_submission"] = copy.deepcopy(roots["final_submission"])
    return evidence


def adapt_evidence(
    raw_dir: str | Path,
    logger: str,
    constraint_family: str,
    tool_types: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Public input adapter dispatch; no argument identifies a gold source."""

    if logger == "native":
        return adapt_native(raw_dir, constraint_family, tool_types)
    return _adapt_online_extended(raw_dir, logger, constraint_family)


__all__ = [
    "NATIVE_FILENAME",
    "PYDANTIC_TOOL_TYPES",
    "adapt_evidence",
    "adapt_native",
    "canonical_json_bytes",
    "evidence_sha256",
    "missing_event_sequences",
    "project_view",
    "read_json",
]
