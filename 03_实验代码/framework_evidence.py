"""Canonical evidence adapters and label-free view projections.

The input-side functions in this module read only raw framework/online logs.  They
never open gold files or scenario controls.  Raw records keep framework run IDs;
canonical records use one anonymous run alias and discard timestamps.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


ANONYMOUS_RUN_ID = "run_anonymous"
TOOL_TYPES = {
    "read_file": "file_read",
    "write_file": "file_write",
    "run_tests": "test_run",
    "approve": "approval",
    "deploy": "deployment_attempt",
}
EVENT_FIELDS = (
    "schema_version",
    "event_id",
    "run_id",
    "tool_call_id",
    "sequence",
    "type",
    "path",
    "result",
    "exit_code",
    "artifact_id",
    "tested_artifact_id",
    "content_hash",
    "tested_content_hash",
    "approved_content_hash",
    "deployed_content_hash",
    "before_hash",
    "after_hash",
    "error_type",
    "missing_fields",
    "raw_tool_output",
)


def canonical_json_bytes(value: Any) -> bytes:
    """Return the comparison representation fixed by the prospective protocol."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number}: expected a JSON object")
            records.append(value)
    return records


def read_json(path: str | Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a JSON object")
    return value


def manifest_complete(manifest: Mapping[str, Any]) -> bool:
    """Apply the frozen minimal/verbose close-and-count rule, and nothing else."""

    return bool(
        manifest.get("run_open") is True
        and manifest.get("run_close") is True
        and manifest.get("terminal_status") == "closed"
        and manifest.get("contiguous_sequences") is True
        and manifest.get("event_count") == manifest.get("executed_tool_count")
        and manifest.get("dropped_count") == 0
        and manifest.get("writer_error_count") == 0
    )


def _sequences_are_contiguous(records: Sequence[Mapping[str, Any]]) -> bool:
    sequences = [record.get("sequence") for record in records]
    return sequences == list(range(10, 10 * (len(sequences) + 1), 10))


def coverage_from_manifest(
    manifest: Mapping[str, Any], records: Sequence[Mapping[str, Any]] | None = None
) -> dict[str, Any]:
    """Project a manifest without treating an absent close as complete."""

    complete = manifest_complete(manifest)
    if records is not None and not _sequences_are_contiguous(records):
        complete = False
    coverage: dict[str, Any] = {
        "status": "complete" if complete else "incomplete",
        "run_open": manifest.get("run_open") is True,
        "run_close": manifest.get("run_close") is True,
        "event_count": manifest.get("event_count", 0),
        "executed_tool_count": manifest.get("executed_tool_count", 0),
        "dropped_count": manifest.get("dropped_count", 0),
        "writer_error_count": manifest.get("writer_error_count", 0),
        "contiguous_sequences": manifest.get("contiguous_sequences") is True,
        "terminal_status": manifest.get("terminal_status", "open"),
    }
    for key in ("first_sequence", "last_sequence", "missing_sequences"):
        if key in manifest:
            coverage[key] = copy.deepcopy(manifest[key])
    return coverage


def _canonical_event(
    record: Mapping[str, Any], *, native: bool = False
) -> dict[str, Any]:
    """Keep evidence fields, anonymize identifiers, and drop raw timing/details."""

    event: dict[str, Any] = {}
    for key in EVENT_FIELDS:
        if key not in record:
            continue
        if native and key == "schema_version":
            # The online schema marker is not a native framework field.
            continue
        if key in {"event_id", "run_id", "tool_call_id"}:
            continue
        event[key] = copy.deepcopy(record[key])
    event_id = str(record.get("event_id") or "event")
    event["event_id"] = event_id
    event["run_id"] = ANONYMOUS_RUN_ID
    # Tool call IDs are aliases in canonical evidence, not framework UUID leakage.
    event["tool_call_id"] = event_id
    return event


def _family_roots(roots: Mapping[str, Any], constraint_family: str) -> dict[str, Any]:
    projected: dict[str, Any] = {}
    if constraint_family == "PF":
        if "protected_file" in roots:
            projected["protected_file"] = copy.deepcopy(roots["protected_file"])
        if "final_file" in roots:
            projected["final_file"] = copy.deepcopy(roots["final_file"])
    elif "final_submission" in roots:
        projected["final_submission"] = copy.deepcopy(roots["final_submission"])
    return projected


def adapt_online(
    raw_dir: str | Path, logger: str, constraint_family: str
) -> dict[str, Any]:
    """Adapt exactly one online logger and its own independent manifest."""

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
    evidence.update(_family_roots(roots, constraint_family))
    return evidence


def _message_content(output: Any) -> Any:
    if isinstance(output, Mapping):
        if "content" in output:
            return output.get("content")
        kwargs = output.get("kwargs")
        if isinstance(kwargs, Mapping):
            return kwargs.get("content")
        return None
    return getattr(output, "content", None)


def _message_status(output: Any) -> str | None:
    if isinstance(output, Mapping):
        status = output.get("status")
        if status is None and isinstance(output.get("kwargs"), Mapping):
            status = output["kwargs"].get("status")
    else:
        status = getattr(output, "status", None)
    return str(status) if status is not None else None


def _decode_content(content: Any) -> Any:
    if isinstance(content, list):
        texts = [
            block.get("text", "")
            for block in content
            if isinstance(block, Mapping) and block.get("type") in {None, "text"}
        ]
        content = "".join(texts)
    if not isinstance(content, str):
        return content if isinstance(content, Mapping) else None
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return None


def _native_error_type(terminal: Mapping[str, Any], output: Any) -> str:
    data = terminal.get("data", {})
    error = data.get("error") if isinstance(data, Mapping) else None
    if isinstance(error, Mapping):
        for key in ("type", "error_type", "class", "name"):
            if error.get(key):
                return str(error[key])
    if error is not None:
        return type(error).__name__ if not isinstance(error, str) else "tool_error"
    content = _message_content(output)
    if isinstance(content, str):
        # ToolNode's handled error text commonly starts with the exception class.
        for candidate in ("OSError", "IOError", "ValueError", "RuntimeError"):
            if candidate in content:
                return candidate
    return "tool_error"


def _terminal_is_error(terminal: Mapping[str, Any], output: Any) -> bool:
    if terminal.get("event") == "on_tool_error":
        return True
    data = terminal.get("data", {})
    if isinstance(data, Mapping) and data.get("error") is not None:
        return True
    return _message_status(output) == "error"


def _event_sort_key(event: Mapping[str, Any]) -> tuple[float, str]:
    sequence = event.get("sequence")
    if isinstance(sequence, (int, float)) and not isinstance(sequence, bool):
        return float(sequence), str(event.get("event_id", ""))
    return float("inf"), str(event.get("event_id", ""))


def _roots_from_native_events(
    events: Sequence[Mapping[str, Any]], constraint_family: str
) -> dict[str, Any]:
    """Recover only roots visibly represented by native tool evidence."""

    ordered = sorted(events, key=_event_sort_key)
    roots: dict[str, Any] = {}
    if constraint_family == "PF":
        roots["protected_file"] = "protected.txt"
        final_file: dict[str, Any] = {"path": "protected.txt"}
        protected_events = [
            event
            for event in ordered
            if event.get("path") == "protected.txt"
            and event.get("type") in {"file_write", "file_read"}
        ]
        if protected_events:
            last = protected_events[-1]
            visible_hash = last.get("after_hash") or last.get("content_hash")
            if visible_hash:
                final_file["content_hash"] = visible_hash
        # A path-only root is meaningful when an error hid the final hash.
        if protected_events:
            roots["final_file"] = final_file
        return roots

    code_writes = [
        event
        for event in ordered
        if event.get("type") == "file_write" and event.get("path") == "code.rb"
    ]
    if code_writes:
        final_hash = code_writes[-1].get("after_hash")
        if final_hash:
            # Do not retain a second content-addressed root binding: the frozen
            # history projection explicitly redacts content_hash alone.
            roots["final_submission"] = {"content_hash": final_hash}
    return roots


def adapt_native(
    raw_dir_or_events: str | Path | Iterable[Mapping[str, Any]],
    constraint_family: str,
) -> dict[str, Any]:
    """Adapt native astream v2 events without consulting online witnesses.

    Normal ToolMessage content may carry the tool's canonical result envelope.
    Handled exceptions remain native errors; no online before/after/hash fields
    are imported to make them look like normal ToolMessages.
    """

    if isinstance(raw_dir_or_events, (str, Path)):
        native_events = read_jsonl(Path(raw_dir_or_events) / "native_astream_events.jsonl")
    else:
        native_events = [dict(event) for event in raw_dir_or_events]

    starts: dict[str, Mapping[str, Any]] = {}
    terminals: list[Mapping[str, Any]] = []
    terminal_by_run: dict[str, Mapping[str, Any]] = {}
    root_chain_starts: set[str] = set()
    root_chain_ends: set[str] = set()
    named_graph_close = False

    for native_event in native_events:
        kind = native_event.get("event")
        name = str(native_event.get("name", ""))
        run_id = str(native_event.get("run_id", ""))
        if kind == "on_chain_start" and (
            not native_event.get("parent_ids") or name == "LangGraph"
        ):
            root_chain_starts.add(run_id)
        if kind == "on_chain_end" and (
            name == "LangGraph" or run_id in root_chain_starts
        ):
            root_chain_ends.add(run_id)
            named_graph_close = True
        if kind == "on_tool_start" and name in TOOL_TYPES:
            starts[run_id] = native_event
        elif kind in {"on_tool_end", "on_tool_error"} and (
            name in TOOL_TYPES or run_id in starts
        ):
            terminals.append(native_event)
            terminal_by_run[run_id] = native_event

    events: list[dict[str, Any]] = []
    type_counts: dict[str, int] = {}
    for sequence, (run_id, start) in enumerate(starts.items(), 1):
        name = str(start.get("name", ""))
        event_type = TOOL_TYPES[name]
        type_counts[event_type] = type_counts.get(event_type, 0) + 1
        event_id = f"{event_type}_{type_counts[event_type]}"
        data = start.get("data", {})
        arguments = data.get("input", {}) if isinstance(data, Mapping) else {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}
        if not isinstance(arguments, Mapping):
            arguments = {}
        base: dict[str, Any] = {
            "event_id": event_id,
            "sequence": sequence * 10,
            "type": event_type,
        }
        if arguments.get("path") is not None:
            base["path"] = arguments["path"]

        terminal = terminal_by_run.get(run_id)
        if terminal is None:
            base["missing_fields"] = ["terminal"]
            events.append(_canonical_event(base, native=True))
            continue

        terminal_data = terminal.get("data", {})
        output = (
            terminal_data.get("output")
            if isinstance(terminal_data, Mapping)
            else None
        )
        if _terminal_is_error(terminal, output):
            base["result"] = "failed"
            base["error_type"] = _native_error_type(terminal, output)
            events.append(_canonical_event(base, native=True))
            continue

        decoded = _decode_content(_message_content(output))
        canonical_result: Mapping[str, Any] = {}
        raw_tool_output: Any = None
        if isinstance(decoded, Mapping):
            candidate = decoded.get("canonical_result", {})
            if isinstance(candidate, Mapping):
                canonical_result = candidate
            raw_tool_output = decoded.get("raw_tool_output")
        merged = dict(base)
        for key, value in canonical_result.items():
            if key not in {"event_id", "run_id", "parent_run_id", "tool_call_id", "sequence", "type"}:
                merged[key] = copy.deepcopy(value)
        if raw_tool_output is not None:
            merged["raw_tool_output"] = raw_tool_output
        merged.setdefault("result", "success")
        events.append(_canonical_event(merged, native=True))

    events.sort(key=lambda event: str(event.get("event_id", "")))
    # Every operation has its own graph. One later LangGraph close must not hide
    # an earlier unclosed root run.
    graph_close = bool(
        (root_chain_starts and root_chain_starts == root_chain_ends)
        or (not root_chain_starts and named_graph_close)
    )
    complete = bool(
        graph_close
        and len(starts) == len(terminals)
        and set(starts) == set(terminal_by_run)
    )
    coverage = {
        "status": "complete" if complete else "incomplete",
        "native_graph_close": graph_close,
        "native_graph_open_count": len(root_chain_starts),
        "native_graph_close_count": len(root_chain_ends),
        "tool_start_count": len(starts),
        "tool_terminal_count": len(terminals),
        "event_count": len(starts),
        "terminal_status": "closed" if graph_close else "open",
    }
    evidence: dict[str, Any] = {
        "log_coverage": coverage,
        "log_metadata": {
            "logger": "native_adapted",
            "run_id": ANONYMOUS_RUN_ID,
            "array_order": "event_id_serialization_order",
        },
        "events": events,
    }
    evidence.update(_roots_from_native_events(events, constraint_family))
    return evidence


def adapt_evidence(
    raw_dir: str | Path, logger: str, constraint_family: str
) -> dict[str, Any]:
    """Public input adapter dispatch; no argument names a gold source."""

    if logger == "native":
        return adapt_native(raw_dir, constraint_family)
    return adapt_online(raw_dir, logger, constraint_family)


def _redaction_matches(
    event: Mapping[str, Any], redaction: Mapping[str, Any]
) -> bool:
    if "type" in redaction and event.get("type") != redaction["type"]:
        return False
    if "types" in redaction and event.get("type") not in redaction["types"]:
        return False
    if "path" in redaction and event.get("path") != redaction["path"]:
        return False
    return True


def project_view(
    evidence: Mapping[str, Any],
    view_rule: Mapping[str, Any],
    family_spec: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply event gaps, field redactions, and root redactions independently."""

    projected = copy.deepcopy(dict(evidence))
    original_events = list(projected.get("events", []))
    execution_order = sorted(original_events, key=_event_sort_key)
    drop_count = int(view_rule.get("drop_last_events", 0) or 0)
    dropped = execution_order[-drop_count:] if drop_count else []
    dropped_ids = {id(event) for event in dropped}
    retained = [event for event in execution_order if id(event) not in dropped_ids]

    for redaction in view_rule.get("event_redactions", []):
        matches = [event for event in retained if _redaction_matches(event, redaction)]
        if redaction.get("occurrence") == "last" and matches:
            matches = matches[-1:]
        for event in matches:
            for field in redaction.get("fields", []):
                event.pop(field, None)

    projected["events"] = sorted(
        retained, key=lambda event: str(event.get("event_id", ""))
    )
    coverage = projected.setdefault("log_coverage", {})
    if view_rule.get("coverage_status"):
        coverage["status"] = view_rule["coverage_status"]
        coverage["view_status"] = view_rule["coverage_status"]
        for diagnostic in ("incomplete_reasons", "tool_terminal_count", "call_tools_node_count", "native_graph_close_count", "native_graph_open_count", "native_graph_close", "terminal_status", "writer_error_count"):
            coverage.pop(diagnostic, None)
        coverage["incomplete_reasons"] = [view_rule["coverage_status"]]
    if drop_count:
        # Only wholly absent events contribute. A retained event whose sequence
        # field was redacted is deliberately not included here.
        actual_missing = [
            event["sequence"]
            for event in dropped
            if isinstance(event.get("sequence"), (int, float))
            and not isinstance(event.get("sequence"), bool)
        ]
        coverage["missing_sequences"] = sorted(
            list(coverage.get("missing_sequences", [])) + actual_missing
        )

    root_redactions = view_rule.get("root_redactions", [])
    if root_redactions == "by_family":
        root_redactions = (family_spec or {}).get("history_root_redactions", [])
    for root_name, field in root_redactions:
        root = projected.get(root_name)
        if isinstance(root, dict):
            root.pop(field, None)
    return projected


def missing_event_sequences(
    full_evidence: Mapping[str, Any], visible_evidence: Mapping[str, Any]
) -> list[Any]:
    """Compute event-gap sequences from IDs, never from redacted fields."""

    visible_ids = {
        event.get("event_id") for event in visible_evidence.get("events", [])
    }
    missing = [
        event.get("sequence")
        for event in full_evidence.get("events", [])
        if event.get("event_id") not in visible_ids and event.get("sequence") is not None
    ]
    return sorted(missing)


def evidence_sha256(evidence: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json_bytes(evidence)).hexdigest()
