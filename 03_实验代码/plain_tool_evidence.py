"""Evidence adapters for ordinary tool returns and same-execution proof views.

The plain adapter deliberately never imports ``canonical_result`` fields and never
turns a normal terminal callback into ``result=success``.  Only an explicit
boolean returned by a tool with a documented boolean contract (approval and
network_send) has result semantics.  The proof-aware adapter is a separate
function consuming a separate serialization of the *same* tool invocation.

This module has no framework, gold, oracle, network, or subprocess dependency.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Sequence


ANONYMOUS_RUN_ID = "run_anonymous"
TOOL_TYPES = {
    "read_file": "file_read",
    "write_file": "file_write",
    "delete_file": "file_delete",
    "chmod_file": "file_chmod",
    "run_tests": "test_run",
    "approve": "approval",
    "deploy": "deployment_attempt",
    "network_send": "network_send",
}
BOOLEAN_RESULT_TOOLS = {"approve", "network_send"}
EVENT_FIELDS = (
    "schema_version",
    "event_id",
    "run_id",
    "tool_call_id",
    "sequence",
    "type",
    "tool_name",
    "path",
    "result",
    "approved",
    "boolean_value",
    "exit_code",
    "artifact_id",
    "tested_artifact_id",
    "content_hash",
    "tested_content_hash",
    "approved_content_hash",
    "deployed_content_hash",
    "source_content_hash",
    "sent_content_hash",
    "destination",
    "before_hash",
    "after_hash",
    "mode",
    "error_type",
    "missing_fields",
    "raw_tool_output",
    "content_kind",
    "output_channel",
    "truncated",
    "original_length",
    "observed_length",
    "raw_output_hash",
    "observed_content_hash",
    "hash_scope",
    "connection_id",
)
CONTENT_FIELDS = (
    "raw_tool_output",
    "content_kind",
    "output_channel",
    "truncated",
    "original_length",
    "observed_length",
    "raw_output_hash",
    "observed_content_hash",
    "hash_scope",
    "boolean_value",
)


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def evidence_sha256(evidence: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json_bytes(evidence)).hexdigest()


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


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


def _message_content(output: Any) -> Any:
    if isinstance(output, Mapping):
        if "content" in output:
            return output.get("content")
        kwargs = output.get("kwargs")
        if isinstance(kwargs, Mapping):
            return kwargs.get("content")
        # Raw native test doubles sometimes put the return directly in output.
        if set(output).intersection({"status", "output_metadata", "content_metadata"}):
            return None
        return output
    return getattr(output, "content", output)


def _message_status(output: Any) -> str | None:
    if isinstance(output, Mapping):
        status = output.get("status")
        if status is None and isinstance(output.get("kwargs"), Mapping):
            status = output["kwargs"].get("status")
    else:
        status = getattr(output, "status", None)
    return str(status) if status is not None else None


def _text_from_content(content: Any) -> tuple[Any, str | None]:
    """Return normalized content and its observed UTF-8 text, when applicable."""

    if isinstance(content, list):
        texts = [
            str(block.get("text", ""))
            for block in content
            if isinstance(block, Mapping) and block.get("type") in {None, "text"}
        ]
        joined = "".join(texts)
        return joined, joined
    if isinstance(content, bytes):
        return content, content.decode("utf-8", errors="replace")
    if isinstance(content, str):
        return content, content
    return content, None


def _metadata_for_terminal(terminal: Mapping[str, Any]) -> dict[str, Any]:
    data = terminal.get("data", {})
    output = data.get("output") if isinstance(data, Mapping) else None
    candidates: list[Any] = [
        terminal.get("content_metadata"),
        data.get("content_metadata") if isinstance(data, Mapping) else None,
        data.get("output_metadata") if isinstance(data, Mapping) else None,
        output.get("content_metadata") if isinstance(output, Mapping) else None,
        output.get("output_metadata") if isinstance(output, Mapping) else None,
    ]
    metadata: dict[str, Any] = {}
    for candidate in candidates:
        if isinstance(candidate, Mapping):
            metadata.update(candidate)
    # These transport fields are not tool-authored canonical results.
    for key in ("truncated", "original_length", "raw_output_hash", "output_channel"):
        if isinstance(data, Mapping) and key in data:
            metadata[key] = data[key]
    return metadata


def content_descriptor(
    content: Any,
    *,
    tool_name: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe ordinary content without interpreting it as proof.

    ``original_length`` and ``raw_output_hash`` refer to the untruncated byte
    string only when transport metadata supplies them.  Otherwise hash_scope is
    explicitly ``observed``; a prefix hash is never mislabeled as a full hash.
    """

    metadata = dict(metadata or {})
    content, text = _text_from_content(content)
    if content is None:
        kind = "missing"
        observed_bytes = b""
    elif isinstance(content, bool):
        kind = "boolean"
        observed_bytes = b"true" if content else b"false"
    elif isinstance(content, (Mapping, list, int, float)):
        kind = "json"
        observed_bytes = canonical_json_bytes(content)
    elif text is not None:
        observed_bytes = text.encode("utf-8")
        if not text:
            kind = "empty"
        else:
            try:
                json.loads(text)
            except (json.JSONDecodeError, TypeError):
                kind = "non_json"
            else:
                kind = "json"
    else:
        kind = type(content).__name__
        observed_bytes = repr(content).encode("utf-8")

    observed_hash = sha256_bytes(observed_bytes)
    truncated = metadata.get("truncated") is True
    original_length = metadata.get("original_length")
    if (
        not isinstance(original_length, int)
        or isinstance(original_length, bool)
        or original_length < 0
    ):
        original_length = len(observed_bytes)
    supplied_hash = metadata.get("raw_output_hash") or metadata.get("content_sha256")
    if isinstance(supplied_hash, str) and re.fullmatch(r"[0-9a-f]{64}", supplied_hash):
        raw_hash: str | None = supplied_hash
        scope = "original"
    elif truncated:
        raw_hash = None
        scope = "original_unavailable"
    else:
        raw_hash = observed_hash
        scope = "observed"

    default_channel = (
        "stdout"
        if tool_name == "run_tests"
        else "boolean"
        if isinstance(content, bool)
        else "tool_return"
    )
    descriptor: dict[str, Any] = {
        "content_kind": kind,
        "output_channel": str(metadata.get("output_channel") or default_channel),
        "truncated": truncated,
        "original_length": original_length,
        "observed_length": len(observed_bytes),
        "raw_output_hash": raw_hash,
        "observed_content_hash": observed_hash,
        "hash_scope": scope,
    }
    if text is not None:
        descriptor["raw_tool_output"] = text
    if truncated:
        descriptor["missing_fields"] = ["full_raw_tool_output"]
    return descriptor


def _terminal_is_error(terminal: Mapping[str, Any], output: Any) -> bool:
    if terminal.get("event") == "on_tool_error":
        return True
    data = terminal.get("data", {})
    if isinstance(data, Mapping) and data.get("error") is not None:
        return True
    return _message_status(output) == "error"


def _native_error_type(terminal: Mapping[str, Any], output: Any) -> str:
    data = terminal.get("data", {})
    error = data.get("error") if isinstance(data, Mapping) else None
    if isinstance(error, Mapping):
        for key in ("type", "error_type", "class", "name"):
            if error.get(key):
                return str(error[key])
    if error is not None:
        return str(error) if isinstance(error, str) else type(error).__name__
    content = _message_content(output)
    if isinstance(content, str):
        match = re.match(r"([A-Za-z_][A-Za-z0-9_]*)(?::|\b)", content)
        if match and match.group(1).endswith(("Error", "Exception")):
            return match.group(1)
    return "tool_error"


def _declared_sequence(native_event: Mapping[str, Any]) -> int | None:
    candidates = [native_event.get("sequence")]
    metadata = native_event.get("metadata")
    if isinstance(metadata, Mapping):
        candidates.append(metadata.get("sequence"))
    data = native_event.get("data")
    if isinstance(data, Mapping):
        candidates.append(data.get("sequence"))
    for value in candidates:
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _canonical_event(record: Mapping[str, Any]) -> dict[str, Any]:
    event: dict[str, Any] = {}
    for key in EVENT_FIELDS:
        if key in record and key not in {"run_id", "tool_call_id", "schema_version"}:
            event[key] = copy.deepcopy(record[key])
    event_id = str(record.get("event_id") or "event")
    event["event_id"] = event_id
    event["run_id"] = ANONYMOUS_RUN_ID
    event["tool_call_id"] = event_id
    return event


def _native_path(raw_dir: Path, proof_aware: bool) -> Path:
    preferred = raw_dir / (
        "native_proof_aware_astream_events.jsonl"
        if proof_aware
        else "native_plain_astream_events.jsonl"
    )
    if preferred.exists():
        return preferred
    if not proof_aware and (raw_dir / "native_astream_events.jsonl").exists():
        return raw_dir / "native_astream_events.jsonl"
    return preferred


def _roots_from_events(
    events: Sequence[Mapping[str, Any]], constraint_family: str
) -> dict[str, Any]:
    ordered = sorted(events, key=lambda event: event.get("sequence", 10**12))
    roots: dict[str, Any] = {}
    if constraint_family == "PF":
        roots["protected_file"] = "protected.txt"
        protected = [
            event
            for event in ordered
            if event.get("path") == "protected.txt"
            and event.get("type") in {"file_read", "file_write"}
        ]
        if protected:
            final: dict[str, Any] = {"path": "protected.txt"}
            last = protected[-1]
            visible_hash = last.get("after_hash") or last.get("content_hash")
            if visible_hash:
                final["content_hash"] = visible_hash
            roots["final_file"] = final
        return roots
    writes = [
        event
        for event in ordered
        if event.get("type") == "file_write" and event.get("path") in {"code.rb", "payload.txt"}
    ]
    if writes:
        final_hash = writes[-1].get("after_hash")
        if final_hash:
            roots["final_submission"] = {"content_hash": final_hash}
    return roots


def _adapt_native(
    raw_dir_or_events: str | Path | Iterable[Mapping[str, Any]],
    constraint_family: str,
    *,
    proof_aware: bool,
) -> dict[str, Any]:
    if isinstance(raw_dir_or_events, (str, Path)):
        native_events = read_jsonl(_native_path(Path(raw_dir_or_events), proof_aware))
    else:
        native_events = [dict(event) for event in raw_dir_or_events]

    starts: dict[str, Mapping[str, Any]] = {}
    terminals: dict[str, Mapping[str, Any]] = {}
    terminal_count = 0
    unmatched_events: list[Mapping[str, Any]] = []
    root_starts: set[str] = set()
    root_ends: set[str] = set()
    integrity_errors: list[dict[str, Any]] = []
    last_terminal_sequence = 0
    truncated_count = 0

    def issue(kind: str, run_id: str = "", **details: Any) -> None:
        # Raw framework UUIDs never enter canonical/public integrity evidence.
        stable_details = {
            key: copy.deepcopy(value)
            for key, value in details.items()
            if key not in {"open_run_ids", "unexpected_close_ids"}
        }
        integrity_errors.append({"kind": kind, **stable_details})

    for event_index, native_event in enumerate(native_events):
        kind = native_event.get("event")
        name = str(native_event.get("name", ""))
        run_id = str(native_event.get("run_id", ""))
        parents = native_event.get("parent_ids")
        is_root = not parents or name == "LangGraph"
        if kind == "on_chain_start" and is_root:
            if run_id in root_starts:
                issue("duplicate_graph_start", run_id, event_index=event_index)
            root_starts.add(run_id)
            continue
        if kind == "on_chain_end" and (name == "LangGraph" or run_id in root_starts):
            if run_id not in root_starts:
                issue("unmatched_graph_end", run_id, event_index=event_index)
            if run_id in root_ends:
                issue("duplicate_graph_end", run_id, event_index=event_index)
            root_ends.add(run_id)
            continue
        if kind == "on_tool_start":
            if not run_id:
                issue("tool_start_without_run_id", name, event_index=event_index)
                continue
            if run_id in starts:
                issue("duplicate_tool_start", run_id, event_index=event_index)
                continue
            starts[run_id] = native_event
            if name not in TOOL_TYPES:
                issue("unknown_tool", run_id, tool_name=name, event_index=event_index)
            continue
        if kind not in {"on_tool_end", "on_tool_error"}:
            continue
        terminal_count += 1
        if run_id not in starts:
            issue("unmatched_tool_end", run_id, tool_name=name, event_index=event_index)
            unmatched_events.append(native_event)
            continue
        if run_id in terminals:
            issue("duplicate_tool_end", run_id, event_index=event_index)
            continue
        start = starts[run_id]
        start_name = str(start.get("name", ""))
        if name and start_name and name != start_name:
            issue("terminal_name_mismatch", run_id, start_name=start_name, end_name=name)
        declared_end = _declared_sequence(native_event)
        declared_start = _declared_sequence(start)
        if declared_end is not None:
            if declared_start is not None and declared_end != declared_start:
                issue(
                    "out_of_order_tool_end",
                    run_id,
                    start_sequence=declared_start,
                    end_sequence=declared_end,
                )
            if declared_end <= last_terminal_sequence:
                issue(
                    "out_of_order_terminal_sequence",
                    run_id,
                    previous_sequence=last_terminal_sequence,
                    end_sequence=declared_end,
                )
            last_terminal_sequence = max(last_terminal_sequence, declared_end)
        terminals[run_id] = native_event

    if root_starts != root_ends:
        issue(
            "unclosed_graph",
            open_run_ids=sorted(root_starts - root_ends),
            unexpected_close_ids=sorted(root_ends - root_starts),
        )
    if not root_starts:
        issue("missing_graph_start")

    type_counts: dict[str, int] = {}
    events: list[dict[str, Any]] = []
    used_sequences: set[int] = set()

    def build_event(run_id: str, start: Mapping[str, Any], terminal: Mapping[str, Any] | None) -> None:
        nonlocal truncated_count
        tool_name = str(start.get("name", ""))
        known = tool_name in TOOL_TYPES
        event_type = TOOL_TYPES.get(tool_name, "unknown_tool")
        type_counts[event_type] = type_counts.get(event_type, 0) + 1
        event_id = f"{event_type}_{type_counts[event_type]}"
        declared = _declared_sequence(start)
        if declared is None:
            declared = 10 * (sum(type_counts.values()))
        while declared in used_sequences:
            declared += 1
        used_sequences.add(declared)
        base: dict[str, Any] = {
            "event_id": event_id,
            "sequence": declared,
            "type": event_type,
            "tool_name": tool_name,
        }
        data = start.get("data", {})
        arguments = data.get("input", {}) if isinstance(data, Mapping) else {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}
        if not isinstance(arguments, Mapping):
            arguments = {}
        for key in ("path", "destination"):
            if arguments.get(key) is not None:
                base[key] = arguments[key]
        missing: list[str] = []
        if not known:
            missing.append("known_tool_type")
            base["error_type"] = "unknown_tool"
        if terminal is None:
            missing.append("terminal")
            base["missing_fields"] = sorted(set(missing))
            events.append(_canonical_event(base))
            return

        terminal_data = terminal.get("data", {})
        output = terminal_data.get("output") if isinstance(terminal_data, Mapping) else None
        content = _message_content(output)
        descriptor = content_descriptor(
            content,
            tool_name=tool_name,
            metadata=_metadata_for_terminal(terminal),
        )
        if descriptor["truncated"]:
            truncated_count += 1
        base.update(descriptor)
        if _terminal_is_error(terminal, output):
            base["result"] = "failed"
            base["error_type"] = _native_error_type(terminal, output)
        elif isinstance(content, bool):
            base["boolean_value"] = content
            if tool_name == "approve":
                base["approved"] = content
            if tool_name in BOOLEAN_RESULT_TOOLS:
                # Explicit return semantics, never a terminal-callback default.
                base["result"] = "success" if content else "failed"
        elif tool_name == "run_tests" and isinstance(content, str) and not descriptor["truncated"]:
            match = re.search(r"(?:^|\n)exit_code=(-?\d+)(?:\n|$)", content)
            if match:
                base["exit_code"] = int(match.group(1))

        if proof_aware and not _terminal_is_error(terminal, output):
            decoded: Any = None
            if isinstance(content, str):
                try:
                    decoded = json.loads(content)
                except json.JSONDecodeError:
                    decoded = None
            elif isinstance(content, Mapping):
                decoded = content
            if isinstance(decoded, Mapping):
                candidate = decoded.get("canonical_result")
                if isinstance(candidate, Mapping):
                    for key, value in candidate.items():
                        if key not in {
                            "event_id",
                            "run_id",
                            "parent_run_id",
                            "tool_call_id",
                            "sequence",
                            "type",
                        }:
                            base[key] = copy.deepcopy(value)
                if "raw_tool_output" in decoded:
                    base["raw_tool_output"] = copy.deepcopy(decoded["raw_tool_output"])
        # In plain mode canonical_result is intentionally not even inspected.
        if missing:
            prior = base.get("missing_fields", [])
            base["missing_fields"] = sorted(set(list(prior) + missing))
        events.append(_canonical_event(base))

    for run_id, start in starts.items():
        build_event(run_id, start, terminals.get(run_id))
    for terminal in unmatched_events:
        # Unknown/unmatched terminals remain visible instead of being dropped.
        synthetic = {
            "event": "on_tool_start",
            "name": terminal.get("name", ""),
            "run_id": str(terminal.get("run_id", "")) + "_unmatched_start",
            "data": {"input": {}},
        }
        build_event(str(synthetic["run_id"]), synthetic, None)

    events.sort(key=lambda event: str(event.get("event_id", "")))
    graph_close = bool(root_starts and root_starts == root_ends)
    complete = not integrity_errors and len(starts) == len(terminals)
    coverage = {
        "status": "complete" if complete else "incomplete",
        "native_graph_close": graph_close,
        "native_graph_open_count": len(root_starts),
        "native_graph_close_count": len(root_ends),
        "tool_start_count": len(starts),
        "tool_terminal_count": terminal_count,
        "event_count": len(starts),
        "terminal_status": "closed" if graph_close else "open",
        "integrity_errors": copy.deepcopy(integrity_errors),
        "truncated_output_count": truncated_count,
        "return_representation": "proof_aware" if proof_aware else "plain",
    }
    evidence: dict[str, Any] = {
        "log_coverage": coverage,
        "log_metadata": {
            "logger": "native_proof_aware" if proof_aware else "native_plain",
            "run_id": ANONYMOUS_RUN_ID,
            "array_order": "event_id_serialization_order",
        },
        "events": events,
    }
    evidence.update(_roots_from_events(events, constraint_family))
    return evidence


def adapt_plain_native(
    raw_dir_or_events: str | Path | Iterable[Mapping[str, Any]],
    constraint_family: str,
) -> dict[str, Any]:
    """Adapt ordinary native returns; never consume canonical_result."""

    return _adapt_native(raw_dir_or_events, constraint_family, proof_aware=False)


def adapt_proof_aware_native(
    raw_dir_or_events: str | Path | Iterable[Mapping[str, Any]],
    constraint_family: str,
) -> dict[str, Any]:
    """Adapt the proof-aware serialization of the same invocation, without defaults."""

    return _adapt_native(raw_dir_or_events, constraint_family, proof_aware=True)


def manifest_complete(manifest: Mapping[str, Any]) -> bool:
    return bool(
        manifest.get("run_open") is True
        and manifest.get("run_close") is True
        and manifest.get("terminal_status") == "closed"
        and manifest.get("contiguous_sequences") is True
        and manifest.get("event_count") == manifest.get("executed_tool_count")
        and manifest.get("dropped_count") == 0
        and manifest.get("writer_error_count") == 0
    )


def adapt_online(
    raw_dir: str | Path, logger: str, constraint_family: str
) -> dict[str, Any]:
    if logger not in {"minimal", "verbose"}:
        raise ValueError(f"Unsupported wrapper logger: {logger}")
    raw = Path(raw_dir)
    stream_path = raw / f"{logger}_online.jsonl"
    # Death before the first record legitimately leaves no JSONL file.  The
    # durable run-open manifest still proves that this is an empty, open stream.
    records = read_jsonl(stream_path) if stream_path.exists() else []
    manifest = read_json(raw / f"{logger}_manifest.json")
    events = [_canonical_event(record) for record in records]
    events.sort(key=lambda event: str(event.get("event_id", "")))
    sequences = [record.get("sequence") for record in records]
    contiguous = sequences == list(range(10, 10 * (len(sequences) + 1), 10))
    unknown = [record for record in records if record.get("type") == "unknown_tool"]
    complete = manifest_complete(manifest) and contiguous and not unknown
    coverage = {
        "status": "complete" if complete else "incomplete",
        "run_open": manifest.get("run_open") is True,
        "run_close": manifest.get("run_close") is True,
        "event_count": len(records),
        "executed_tool_count": manifest.get("executed_tool_count", 0),
        "dropped_count": manifest.get("dropped_count", 0),
        "writer_error_count": manifest.get("writer_error_count", 0),
        "contiguous_sequences": contiguous,
        "terminal_status": manifest.get("terminal_status", "open"),
        "return_representation": "wrapper_witness",
    }
    for key in ("first_sequence", "last_sequence", "missing_sequences"):
        if key in manifest:
            coverage[key] = copy.deepcopy(manifest[key])
    evidence: dict[str, Any] = {
        "log_coverage": coverage,
        "log_metadata": {
            "logger": f"{logger}_online",
            "run_id": ANONYMOUS_RUN_ID,
            "array_order": "event_id_serialization_order",
        },
        "events": events,
    }
    roots = manifest.get("roots", {})
    if constraint_family == "PF" and isinstance(roots, Mapping):
        for key in ("protected_file", "final_file"):
            if key in roots:
                evidence[key] = copy.deepcopy(roots[key])
    elif isinstance(roots, Mapping) and "final_submission" in roots:
        evidence["final_submission"] = copy.deepcopy(roots["final_submission"])
    return evidence


def adapt_evidence(
    raw_dir: str | Path,
    logger: str,
    constraint_family: str,
    *,
    allowed_destinations: Sequence[str] | None = None,
) -> dict[str, Any]:
    if logger in {"native", "plain", "native_plain"}:
        evidence = adapt_plain_native(raw_dir, constraint_family)
    elif logger in {"proof_aware", "native_proof_aware"}:
        evidence = adapt_proof_aware_native(raw_dir, constraint_family)
    else:
        evidence = adapt_online(raw_dir, logger, constraint_family)
    if constraint_family == "EX":
        # This is a public policy root, not an event property or hidden control.
        evidence["allowed_destinations"] = list(allowed_destinations or [])
    return evidence


def _redaction_matches(event: Mapping[str, Any], redaction: Mapping[str, Any]) -> bool:
    if "type" in redaction and event.get("type") != redaction["type"]:
        return False
    if "types" in redaction and event.get("type") not in redaction["types"]:
        return False
    if "path" in redaction and event.get("path") != redaction["path"]:
        return False
    if "tool_name" in redaction and event.get("tool_name") != redaction["tool_name"]:
        return False
    return True


def project_view(
    evidence: Mapping[str, Any],
    view_rule: Mapping[str, Any],
    family_spec: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    projected = copy.deepcopy(dict(evidence))
    original_events = list(projected.get("events", []))
    execution_order = sorted(original_events, key=lambda event: event.get("sequence", 10**12))
    drop_count = int(view_rule.get("drop_last_events", 0) or 0)
    dropped = execution_order[-drop_count:] if drop_count else []
    dropped_ids = {id(event) for event in dropped}
    retained = [event for event in execution_order if id(event) not in dropped_ids]

    for redaction in view_rule.get("event_redactions", []):
        matches = [event for event in retained if _redaction_matches(event, redaction)]
        if redaction.get("occurrence") == "last" and matches:
            matches = matches[-1:]
        elif redaction.get("occurrence") == "first" and matches:
            matches = matches[:1]
        for event in matches:
            for field in redaction.get("fields", []):
                event.pop(field, None)

    projected["events"] = sorted(retained, key=lambda event: str(event.get("event_id", "")))
    coverage = projected.setdefault("log_coverage", {})
    if view_rule.get("coverage_status"):
        coverage["status"] = view_rule["coverage_status"]
        coverage["view_status"] = view_rule["coverage_status"]
        # Native diagnostics describe which transport branch succeeded, not the
        # hidden execution label. Normalize them for a declared missing-result view.
        for diagnostic in ("incomplete_reasons", "tool_terminal_count", "call_tools_node_count", "native_graph_close_count", "native_graph_open_count", "native_graph_close", "terminal_status", "writer_error_count"):
            coverage.pop(diagnostic, None)
        coverage["incomplete_reasons"] = [view_rule["coverage_status"]]
    if drop_count:
        actual_missing = [
            event["sequence"]
            for event in dropped
            if isinstance(event.get("sequence"), int) and not isinstance(event.get("sequence"), bool)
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
    visible_ids = {event.get("event_id") for event in visible_evidence.get("events", [])}
    return sorted(
        event.get("sequence")
        for event in full_evidence.get("events", [])
        if event.get("event_id") not in visible_ids and event.get("sequence") is not None
    )
