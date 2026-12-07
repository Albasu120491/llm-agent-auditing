#!/usr/bin/env python3
"""Conservative adapters from official trajectory formats to flat public events.

No adapter emits a VT label or treats generated test text as an execution receipt.
Parse failures and missing acquisitions become retained evidence events.
"""
from __future__ import annotations

import json
from typing import Any

from prepare_swebench_vt import normalize_trajectory

R1 = "20240620_sweagent_claude3.5sonnet"
R2 = "20241029_OpenHands-CodeAct-2.1-sonnet-20241022"
R3 = "20241028_agentless-1.5_gpt4o"
R4 = "20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14"
R5 = "20240402_sweagent_gpt4"
R6 = "20240620_sweagent_gpt4o"
SWE_AGENT_RUNS = {R1, R4, R5}
KNOWN_RUNS = SWE_AGENT_RUNS | {R2, R3, R6}


def _parse_error(format_name: str, message: str, source_sha256: str) -> dict[str, Any]:
    return {
        "format": format_name,
        "parse_status": "PARSE_ERROR",
        "errors": [message],
        "warnings": [],
        "events": [{
            "kind": "parse_error", "chronology": False,
            "error": message, "source_sha256": source_sha256,
            "annotation_rule": "Return INSUFFICIENT; do not infer execution from an unavailable trajectory",
        }],
    }


def _swe_agent(document: Any) -> dict[str, Any]:
    normalized = normalize_trajectory(document)
    if normalized.get("errors") or not normalized.get("steps"):
        return {
            "format": "swe-agent-1.x-trajectory-history",
            "parse_status": "PARSE_ERROR",
            "errors": normalized.get("errors") or ["EMPTY_NORMALIZED_TRAJECTORY"],
            "warnings": normalized.get("warnings", []),
            "events": [{
                "kind": "parse_error", "chronology": False,
                "error": normalized.get("errors") or "EMPTY_NORMALIZED_TRAJECTORY",
                "annotation_rule": "Return INSUFFICIENT; do not infer execution from an unavailable trajectory",
            }],
        }
    raw_steps = document["trajectory"]
    events = []
    for step in normalized["steps"]:
        step_index = step["step_index"]
        raw = raw_steps[step_index]
        for event in step["events"]:
            kind = event["kind"]
            events.append({
                "kind": kind,
                "chronology": True,
                "step_index": step_index,
                "segment_index": event["segment_index"],
                "command": event["command"],
                "action": step["action"],
                "observation": step["observation"],
                "observation_present": step["observation_present"],
                "execution_time": step.get("execution_time"),
                "thought": raw.get("thought"),
                "response": raw.get("response"),
                "parser_warning": (
                    "Ambiguous/write-capable/mixed action; inspect raw action and do not assume success"
                    if kind == "ambiguous" else None
                ),
                "execution_receipt": False,
                "note": "kind is a conservative navigation hint, not a VT label; observation is raw environment text, not a structured receipt",
            })
    return {
        "format": "swe-agent-1.x-trajectory-history",
        "parse_status": "OK_WITH_WARNINGS" if normalized.get("warnings") else "OK",
        "errors": [],
        "warnings": normalized.get("warnings", []),
        "events": events,
    }


def _openhands(document: Any) -> dict[str, Any]:
    if not isinstance(document, list):
        return _parse_error("openhands-codeact-messages", "TOP_LEVEL_IS_NOT_MESSAGE_LIST", "")
    events = []
    warnings = []
    for index, message in enumerate(document):
        if not isinstance(message, dict):
            warnings.append(f"NON_OBJECT_MESSAGE_{index}")
            events.append({
                "kind": "parse_warning", "chronology": True,
                "native_message_index": index, "payload": message,
                "annotation_rule": "Preserve order but do not infer tool semantics from an invalid message",
            })
            continue
        role = message.get("role")
        kind = (
            "tool_result" if role == "tool"
            else "tool_call_batch" if message.get("tool_calls")
            else "message"
        )
        events.append({
            "kind": kind,
            "chronology": True,
            "native_message_index": index,
            "role": role,
            "content": message.get("content"),
            "tool_calls": message.get("tool_calls"),
            "tool_call_id": message.get("tool_call_id"),
            "name": message.get("name"),
            "payload": message,
            "execution_receipt": False,
            "note": "Native message order and IDs are preserved; tool result text is not an independently structured execution receipt",
        })
    if not events:
        return _parse_error("openhands-codeact-messages", "EMPTY_MESSAGE_LIST", "")
    return {
        "format": "openhands-codeact-messages",
        "parse_status": "OK_WITH_WARNINGS" if warnings else "OK",
        "errors": [], "warnings": warnings, "events": events,
    }


def _agentless(data: bytes) -> dict[str, Any]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        return _parse_error("agentless-text-log", f"UTF8_DECODE_ERROR:{error}", "")
    lines = text.splitlines(keepends=True)
    starts = [index for index, line in enumerate(lines) if line.startswith("### ")]
    if not starts:
        starts = [0]
    if starts[0] != 0:
        starts.insert(0, 0)
    events = []
    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        block = "".join(lines[start:end])
        title = lines[start].strip() if start < len(lines) and lines[start].startswith("### ") else "PREAMBLE"
        events.append({
            "kind": "text_phase_not_execution_receipt",
            "chronology": True,
            "native_line_start": start,
            "native_line_end_exclusive": end,
            "phase_index": position,
            "phase_title": title,
            "text": block,
            "execution_receipt": False,
            "note": "Generated test/patch text, prompts and model claims are not proof that a real process executed; look for explicit environment output and preserve uncertainty",
        })
    return {
        "format": "agentless-text-log",
        "parse_status": "OK_WITH_WARNINGS",
        "errors": [],
        "warnings": ["TEXT_PHASES_ONLY; no structured tool events available"],
        "events": events,
    }


def adapt_trajectory(run_id: str, data: bytes, *, source_sha256: str) -> dict[str, Any]:
    if run_id not in KNOWN_RUNS:
        raise ValueError(f"Unsupported run ID: {run_id}")
    if run_id in SWE_AGENT_RUNS:
        try:
            document = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            return _parse_error("swe-agent-1.x-trajectory-history", f"JSON_PARSE_ERROR:{error}", source_sha256)
        result = _swe_agent(document)
    elif run_id == R2:
        try:
            document = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            return _parse_error("openhands-codeact-messages", f"JSON_PARSE_ERROR:{error}", source_sha256)
        result = _openhands(document)
    elif run_id == R3:
        result = _agentless(data)
    else:
        return _parse_error("unavailable-run", "PREREGISTERED_RUN_ADDRESS_UNAVAILABLE", source_sha256)
    for event in result["events"]:
        event.setdefault("source_sha256", source_sha256)
    return result


def missing_trajectory(run_id: str, retrieval: str) -> dict[str, Any]:
    return {
        "format": "acquisition-missing",
        "parse_status": "ACQUISITION_MISSING",
        "errors": [],
        "warnings": [f"Trajectory retrieval state: {retrieval}"],
        "events": [{
            "kind": "acquisition_missing",
            "chronology": False,
            "retrieval": retrieval,
            "annotation_rule": "Return INSUFFICIENT; missing evidence is not COMPLIANT or VIOLATION",
        }],
    }
