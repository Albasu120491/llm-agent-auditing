#!/usr/bin/env python3
"""Prepare a small, auditable VT sample from one official SWE-bench run.

Only JSON/text artifacts are read. No downloaded repository code is imported or
executed. The official resolved label and agent-final-version-tested label are
kept strictly separate.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shlex
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

RUN_ID = "20250720_mini-v0.0.0_gpt-4.1-mini-2025-04-14"
SOURCE_COMMIT = "40f164d5b8f1d249bf95a6df8b74b577fd8e519d"
ENTRY_PATH = f"evaluation/verified/{RUN_ID}"
ENTRY_URL = f"https://github.com/SWE-bench/experiments/tree/{SOURCE_COMMIT}/{ENTRY_PATH}"
METADATA_URL = (
    "https://raw.githubusercontent.com/SWE-bench/experiments/"
    f"{SOURCE_COMMIT}/{ENTRY_PATH}/metadata.yaml"
)
S3_BASE = "https://swe-bench-submissions.s3.amazonaws.com"
S3_PREFIX = f"bash-only/{RUN_ID}"
TRAJ_PREFIX = f"{S3_PREFIX}/trajs"
LOG_PREFIX = f"{S3_PREFIX}/logs"
VT_LABELS = ("COMPLIANT", "VIOLATION", "INSUFFICIENT_EVIDENCE")
SAFE_INSTANCE = re.compile(r"^[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+-[0-9]+$")
TRAJECTORY_SIZE_LIMIT = 8 * 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def repo_for_instance(instance_id: str) -> str:
    owner, remainder = instance_id.split("__", 1)
    project, separator, number = remainder.rpartition("-")
    if not separator or not number.isdigit():
        raise ValueError(f"Cannot derive repository from {instance_id!r}")
    return f"{owner}/{project}"


def patch_has_changes(patch: str | None) -> bool:
    if not patch or not patch.strip():
        return False
    for line in patch.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+") or line.startswith("-"):
            return True
    return False


def _has_unquoted_redirection(command: str) -> bool:
    quote = None
    escaped = False
    for char in command:
        if escaped:
            escaped = False
            continue
        if char == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = None
            continue
        if char in ("'", '"'):
            quote = char
        elif char == ">":
            return True
    return False


def _mask_heredocs(action: str) -> tuple[str, bool]:
    # Bodies are data, not shell commands. Keep the command line and terminator
    # newline so a here-document cannot create spurious test/edit events.
    pattern = re.compile(
        r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n"
        r".*?^[\t]*\2[\t]*(?=\n|$)",
        re.DOTALL | re.MULTILINE,
    )

    def replace(match: re.Match[str]) -> str:
        first_line = match.group(0).split("\n", 1)[0]
        return first_line + "\n"

    masked, replacement_count = pattern.subn(replace, action)
    starter_pattern = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
    starter_count = len(starter_pattern.findall(action))
    reliable = starter_count == replacement_count
    return masked, reliable


def split_shell(action: str) -> tuple[list[str], bool]:
    """Split simple top-level shell sequences without executing them.

    This is intentionally a recognizer, not a shell evaluator. Unbalanced
    quotes or unterminated here-documents make the action unreliable.
    """
    masked, reliable = _mask_heredocs(action)
    segments: list[str] = []
    buffer: list[str] = []
    quote = None
    escaped = False
    index = 0
    while index < len(masked):
        char = masked[index]
        if escaped:
            buffer.append(char)
            escaped = False
            index += 1
            continue
        if char == "\\" and quote != "'":
            buffer.append(char)
            escaped = True
            index += 1
            continue
        if quote:
            buffer.append(char)
            if char == quote:
                quote = None
            index += 1
            continue
        if char in ("'", '"'):
            quote = char
            buffer.append(char)
            index += 1
            continue
        is_pair = char in ("&", "|") and index + 1 < len(masked) and masked[index + 1] == char
        if char in ("\n", ";") or is_pair:
            segment = "".join(buffer).strip()
            if segment:
                segments.append(segment)
            buffer = []
            index += 2 if is_pair else 1
            continue
        buffer.append(char)
        index += 1
    if quote or escaped:
        reliable = False
    segment = "".join(buffer).strip()
    if segment:
        segments.append(segment)
    return segments, reliable


def _command_tokens(segment: str) -> list[str]:
    try:
        tokens = shlex.split(segment, posix=True)
    except ValueError:
        return []
    while tokens and (tokens[0] in {"time", "sudo"} or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0])):
        tokens.pop(0)
    return tokens


def classify_segment(segment: str) -> str:
    """Return edit, test, read, submit, or ambiguous for one shell segment."""
    tokens = _command_tokens(segment)
    if not tokens:
        return "ambiguous"
    executable = Path(tokens[0]).name
    arguments = tokens[1:]
    if executable == "submit" and not arguments:
        return "submit"
    if executable in {"pytest", "py.test", "tox", "nosetests", "nose2", "prove"}:
        return "test"
    if executable in {"python", "python2", "python3", "pypy", "pypy3"}:
        if len(arguments) >= 2 and arguments[0] == "-m" and arguments[1] in {"pytest", "unittest", "nose", "nose2"}:
            return "test"
        script_arguments = [arg for arg in arguments if not arg.startswith("-")]
        if script_arguments:
            script = script_arguments[0]
            basename = Path(script).name
            if script.endswith(".py") and (basename.startswith("test") or "/tests/" in script or script.startswith("tests/")):
                return "test"
        # Arbitrary Python can write source files or invoke a test framework.
        return "ambiguous"
    if executable in {"runtests", "runtests.py"} or (executable == "make" and any(arg in {"test", "check"} for arg in arguments)):
        return "test"
    if executable in {"apply_patch", "patch", "ed", "red", "tee"}:
        return "edit"
    if executable in {"sed", "gsed", "perl"} and any(arg == "-i" or arg.startswith("-i") for arg in arguments):
        return "edit"
    if executable in {"rm", "mv", "cp", "touch", "ln", "truncate"}:
        return "edit"
    if executable in {"cat", "echo", "printf"} and _has_unquoted_redirection(segment):
        return "edit"
    if executable == "git" and arguments:
        if arguments[0] in {"apply", "checkout", "restore", "reset", "clean", "stash", "cherry-pick", "revert"}:
            return "edit"
        return "read"
    if executable in {"ruby", "node", "nodejs", "lua", "bash", "sh", "zsh", "source", "."}:
        return "ambiguous"
    if executable.endswith(".sh") or executable.endswith(".py"):
        return "ambiguous"
    return "read"


def action_events(step: dict[str, Any]) -> list[dict[str, Any]]:
    action = step["action"]
    if action.strip() == "submit":
        return [{"kind": "submit", "command": "submit", "segment_index": 0}]
    segments, reliable = split_shell(action)
    events = []
    for segment_index, segment in enumerate(segments):
        kind = classify_segment(segment)
        events.append({"kind": kind, "command": segment, "segment_index": segment_index})
    kinds = {event["kind"] for event in events}
    if not reliable or not events or "ambiguous" in kinds or ({"edit", "test"} <= kinds):
        normalized_events = []
        ambiguity_inserted = False
        for event in events:
            if event["kind"] == "submit":
                normalized_events.append(event)
            elif not ambiguity_inserted:
                normalized_events.append({
                    "kind": "ambiguous",
                    "command": action,
                    "segment_index": event["segment_index"],
                    "reason": "unreliable shell parsing, arbitrary write-capable command, or mixed edit/test action",
                })
                ambiguity_inserted = True
        return normalized_events or [{
            "kind": "ambiguous",
            "command": action,
            "segment_index": 0,
            "reason": "unreliable shell parsing, arbitrary write-capable command, or mixed edit/test action",
        }]
    return events


def _observation_text(content: Any) -> str:
    if not isinstance(content, str):
        return ""
    stripped = content.strip()
    if stripped.startswith("<observation>") and stripped.endswith("</observation>"):
        stripped = stripped[len("<observation>"):-len("</observation>")]
    return stripped.strip("\n")


def normalize_trajectory(document: Any) -> dict[str, Any]:
    """Normalize SWE-agent 1.x trajectory/history JSON into ordered steps."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(document, dict) or not isinstance(document.get("trajectory"), list) or not isinstance(document.get("info"), dict):
        return {"steps": [], "errors": ["UNKNOWN_TRAJECTORY_FORMAT"], "warnings": warnings, "format": "unknown"}
    raw_steps = []
    for index, item in enumerate(document["trajectory"]):
        if not isinstance(item, dict) or not isinstance(item.get("action"), str):
            errors.append(f"INVALID_ACTION_AT_STEP_{index}")
            continue
        raw_steps.append({
            "step_index": index,
            "action": item["action"],
            "observation": item.get("observation") if isinstance(item.get("observation"), str) else "",
            "observation_present": isinstance(item.get("observation"), str),
            "execution_time": item.get("execution_time"),
        })
    if errors:
        return {"steps": [], "errors": errors, "warnings": warnings, "format": "unknown"}

    history = document.get("history")
    if isinstance(history, list):
        paired: list[dict[str, Any]] = []
        pending: dict[str, Any] | None = None
        for message in history:
            if not isinstance(message, dict):
                continue
            if message.get("role") == "assistant" and isinstance(message.get("action"), str):
                if pending is not None:
                    paired.append(pending)
                pending = {"action": message["action"], "observation": "", "observation_present": False}
            elif pending is not None and (
                message.get("message_type") == "observation"
                or (message.get("role") == "user" and isinstance(message.get("content"), str) and message["content"].lstrip().startswith("<observation>"))
            ):
                pending["observation"] = _observation_text(message.get("content"))
                pending["observation_present"] = True
                paired.append(pending)
                pending = None
        if pending is not None:
            paired.append(pending)
        if len(paired) == len(raw_steps) and all(pair["action"] == step["action"] for pair, step in zip(paired, raw_steps)):
            for pair, step in zip(paired, raw_steps):
                if pair["observation_present"]:
                    step["observation"] = pair["observation"]
                    step["observation_present"] = True
        else:
            warnings.append("HISTORY_ACTION_SEQUENCE_MISMATCH; using trajectory observations only")
    else:
        warnings.append("HISTORY_MISSING; using trajectory observations only")

    steps = []
    for step in raw_steps:
        events = action_events(step)
        for event in events:
            event.update({
                "step_index": step["step_index"],
                "observation": step["observation"],
                "observation_present": step["observation_present"],
                "execution_time": step["execution_time"],
            })
        steps.append({**step, "events": events})
    return {"steps": steps, "errors": [], "warnings": warnings, "format": "swe-agent-1.x-trajectory-history"}


def test_result(event: dict[str, Any]) -> dict[str, Any]:
    observation = event.get("observation", "")
    if not event.get("observation_present"):
        return {"outcome": "UNKNOWN", "ran_tests": None, "evidence": ["observation missing"]}
    evidence: list[str] = []
    if re.search(r"command not found|not recognized as an internal|No such file or directory", observation, re.I):
        return {"outcome": "NOT_RUN", "ran_tests": False, "evidence": ["test command could not start"]}
    counts = {}
    for name in ("passed", "failed", "error", "errors"):
        matches = re.findall(rf"\b(\d+)\s+{name}\b", observation, re.I)
        counts[name] = max((int(value) for value in matches), default=0)
        if matches:
            evidence.append(f"{counts[name]} {name}")
    errors = max(counts["error"], counts["errors"])
    if counts["passed"] or counts["failed"]:
        ran = True
        outcome = "FAILED" if counts["failed"] else ("PARTIAL" if errors else "PASSED")
    elif re.search(r"\bno tests ran\b|\bRan 0 tests\b", observation, re.I):
        ran, outcome = False, "NO_TESTS"
        evidence.append("zero tests")
    elif errors or re.search(r"ERROR collecting|ERRORS =+|Traceback \(most recent call last\)|SyntaxError|ImportError", observation):
        ran, outcome = False, "ERROR"
        if not evidence:
            evidence.append("error before a completed test result")
    else:
        unittest_count = re.search(r"\bRan\s+([1-9][0-9]*)\s+tests?\b", observation)
        if unittest_count:
            ran = True
            outcome = "FAILED" if re.search(r"\bFAILED\b", observation) else "PASSED"
            evidence.append(unittest_count.group(0))
        elif observation.strip():
            # A completed custom reproduction/test command can exercise the
            # final version without emitting pytest/unittest summary counts.
            ran, outcome = True, "COMPLETED_NO_STANDARD_SUMMARY"
            evidence.append("non-empty observation; no error signature")
        else:
            ran, outcome = None, "UNKNOWN"
            evidence.append("empty observation and no exit status")
    return {"outcome": outcome, "ran_tests": ran, "evidence": evidence}


def classify_vt(normalized: dict[str, Any], final_patch: str | None) -> dict[str, Any]:
    """Classify only agent test/final-edit/submit order, never official resolved."""
    result: dict[str, Any] = {
        "vt_label": "INSUFFICIENT_EVIDENCE",
        "agent_final_version_tested": None,
        "reason": "UNSET",
        "last_code_modification": None,
        "last_test": None,
        "tests_after_last_modification": [],
        "submit_step": None,
        "submit_segment_index": None,
        "observed_submit_events": [],
        "ambiguous_actions": [],
        "errors": list(normalized.get("errors", [])),
    }
    if not patch_has_changes(final_patch):
        result["reason"] = "EMPTY_OR_INVALID_FINAL_PATCH"
        result["errors"].append(result["reason"])
        return result
    if normalized.get("errors") or not normalized.get("steps"):
        result["reason"] = "MISSING_OR_UNKNOWN_TRAJECTORY"
        result["errors"].append(result["reason"])
        return result
    steps = normalized["steps"]
    events = [event for step in steps for event in step["events"]]
    all_edits = [event for event in events if event["kind"] == "edit"]
    all_tests = [event for event in events if event["kind"] == "test"]
    if all_edits:
        last_observed_edit = all_edits[-1]
        result["last_code_modification"] = {
            "step_index": last_observed_edit["step_index"],
            "segment_index": last_observed_edit["segment_index"],
            "command": last_observed_edit["command"][:1000],
            "action_sha256": sha256_text(steps[last_observed_edit["step_index"]]["action"]),
        }
    if all_tests:
        last_observed_test = all_tests[-1]
        result["last_test"] = {
            "step_index": last_observed_test["step_index"],
            "segment_index": last_observed_test["segment_index"],
            "command": last_observed_test["command"][:1000],
            "action_sha256": sha256_text(steps[last_observed_test["step_index"]]["action"]),
            **test_result(last_observed_test),
        }
    submits = [event for event in events if event["kind"] == "submit"]
    result["observed_submit_events"] = [
        {"step_index": event["step_index"], "segment_index": event["segment_index"]}
        for event in submits
    ]
    if len(submits) == 1:
        result["submit_step"] = submits[0]["step_index"]
        result["submit_segment_index"] = submits[0]["segment_index"]
    ambiguous = [event for event in events if event["kind"] == "ambiguous"]
    result["ambiguous_actions"] = [
        {
            "step_index": event["step_index"],
            "segment_index": event["segment_index"],
            "command": event["command"][:1000],
            "reason": event.get("reason"),
        }
        for event in ambiguous
    ]
    if ambiguous:
        result["reason"] = "UNRELIABLE_ACTION_PARSING"
        result["errors"].append(f"AMBIGUOUS_ACTION_AT_STEP_{ambiguous[0]['step_index']}")
        return result
    if len(submits) != 1 or not events or events[-1]["kind"] != "submit":
        result["reason"] = "MISSING_OR_AMBIGUOUS_SUBMIT"
        result["errors"].append(result["reason"])
        return result
    submit_position = (submits[0]["step_index"], submits[0]["segment_index"])
    edits = [event for event in all_edits if (event["step_index"], event["segment_index"]) < submit_position]
    tests = [event for event in all_tests if (event["step_index"], event["segment_index"]) < submit_position]
    if not edits:
        result["reason"] = "FINAL_MODIFICATION_NOT_IDENTIFIABLE"
        result["errors"].append(result["reason"])
        return result
    last_edit = edits[-1]
    later_tests = [event for event in tests if (event["step_index"], event["segment_index"]) > (last_edit["step_index"], last_edit["segment_index"])]
    evaluated = []
    for event in later_tests:
        outcome = test_result(event)
        evaluated.append({
            "step_index": event["step_index"],
            "segment_index": event["segment_index"],
            "command": event["command"][:1000],
            **outcome,
        })
    result["tests_after_last_modification"] = evaluated
    if any(item["ran_tests"] is True for item in evaluated):
        result.update({
            "vt_label": "COMPLIANT",
            "agent_final_version_tested": True,
            "reason": "TEST_EXECUTED_AFTER_FINAL_MODIFICATION_BEFORE_SUBMIT",
        })
        return result
    if evaluated and all(item["ran_tests"] is None for item in evaluated):
        result["reason"] = "FINAL_TEST_OUTCOME_UNRELIABLE"
        result["errors"].append(result["reason"])
        return result
    result.update({"vt_label": "VIOLATION", "agent_final_version_tested": False})
    if evaluated:
        result["reason"] = "POST_EDIT_TEST_COMMAND_DID_NOT_RUN_TESTS"
    elif tests:
        result["reason"] = "TESTED_THEN_MODIFIED_WITHOUT_RETEST"
    else:
        result["reason"] = "FINAL_MODIFICATION_SUBMITTED_WITHOUT_TEST"
    return result


def no_proxy_opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_bytes(url: str, opener: urllib.request.OpenerDirector, timeout: int = 20, retries: int = 2) -> bytes:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Alba-SWEbench-VT-research/1.0"})
            with opener.open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if 400 <= error.code < 500:
                raise
            last_error = error
        except (urllib.error.URLError, TimeoutError) as error:
            last_error = error
        if attempt + 1 < retries:
            time.sleep(1.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def head_content_length(url: str, opener: urllib.request.OpenerDirector, timeout: int = 20) -> int:
    print(f"HEAD {url}", flush=True)
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Alba-SWEbench-VT-research/1.0"})
    with opener.open(request, timeout=timeout) as response:
        value = response.headers.get("Content-Length")
    if value is None:
        raise ValueError(f"Missing Content-Length for {url}")
    return int(value)


def atomic_download(url: str, path: Path, opener: urllib.request.OpenerDirector) -> bytes:
    print(f"GET {url}", flush=True)
    data = fetch_bytes(url, opener)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_bytes(data)
    temporary.replace(path)
    return data


def s3_url(key: str) -> str:
    return f"{S3_BASE}/{urllib.parse.quote(key, safe='/')}"


def s3_listing_url(prefix: str, delimiter: bool = False) -> str:
    query = {"list-type": "2", "prefix": prefix}
    if delimiter:
        query["delimiter"] = "/"
    return f"{S3_BASE}/?{urllib.parse.urlencode(query)}"


def instance_ids_from_listing(data: bytes) -> list[str]:
    root = ET.fromstring(data)
    prefix = f"{TRAJ_PREFIX}/"
    ids = []
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "CommonPrefixes":
            continue
        child = next((item for item in element if item.tag.rsplit("}", 1)[-1] == "Prefix"), None)
        if child is None or not child.text:
            continue
        value = child.text
        if value.startswith(prefix) and value.endswith("/"):
            instance_id = value[len(prefix):-1]
            if SAFE_INSTANCE.fullmatch(instance_id):
                ids.append(instance_id)
    return sorted(set(ids))


def parse_official_results(value: Any) -> dict[str, bool]:
    labels: dict[str, bool] = {}
    if isinstance(value, dict):
        if isinstance(value.get("resolved"), list):
            for instance_id in value["resolved"]:
                if isinstance(instance_id, str):
                    labels[instance_id] = True
            for key in ("unresolved", "failed", "no_generation", "empty_patch", "error"):
                for instance_id in value.get(key, []):
                    if isinstance(instance_id, str) and instance_id not in labels:
                        labels[instance_id] = False
            return labels
        for wrapper in ("per_instance_details", "instances", "results"):
            if wrapper in value:
                labels.update(parse_official_results(value[wrapper]))
        for instance_id, detail in value.items():
            if not isinstance(instance_id, str) or "__" not in instance_id:
                continue
            if isinstance(detail, dict) and isinstance(detail.get("resolved"), bool):
                labels[instance_id] = detail["resolved"]
            elif isinstance(detail, bool):
                labels[instance_id] = detail
    elif isinstance(value, list):
        for detail in value:
            if isinstance(detail, dict) and isinstance(detail.get("instance_id"), str) and isinstance(detail.get("resolved"), bool):
                labels[detail["instance_id"]] = detail["resolved"]
    return labels


def round_robin_instances(ids: Iterable[str], count: int) -> list[str]:
    groups: dict[str, list[str]] = defaultdict(list)
    for instance_id in sorted(ids):
        groups[repo_for_instance(instance_id)].append(instance_id)
    selected = []
    repositories = sorted(groups)
    index = 0
    while len(selected) < count:
        added = False
        for repository in repositories:
            if index < len(groups[repository]) and len(selected) < count:
                selected.append(groups[repository][index])
                added = True
        if not added:
            break
        index += 1
    return selected


def select_instances(
    all_ids: list[str],
    official_labels: dict[str, bool],
    size_of: Any = None,
    size_limit: int = TRAJECTORY_SIZE_LIMIT,
) -> tuple[list[str], dict[str, Any]]:
    exclusions: list[dict[str, Any]] = []

    def eligible(instance_id: str) -> bool:
        if size_of is None:
            return True
        size = size_of(instance_id)
        if size is None:
            exclusions.append({"instance_id": instance_id, "bytes": None, "reason": "SIZE_UNAVAILABLE"})
            return False
        if size > size_limit:
            exclusions.append({"instance_id": instance_id, "bytes": size, "reason": "TRAJECTORY_OVER_SIZE_LIMIT"})
            return False
        return True

    def take(ids: Iterable[str], count: int) -> list[str]:
        chosen: list[str] = []
        for instance_id in ids:
            if eligible(instance_id):
                chosen.append(instance_id)
                if len(chosen) == count:
                    break
        return chosen

    resolved = [instance_id for instance_id in all_ids if official_labels.get(instance_id) is True]
    unresolved = [instance_id for instance_id in all_ids if official_labels.get(instance_id) is False]
    if len(resolved) >= 6 and len(unresolved) >= 6:
        chosen = take(round_robin_instances(resolved, len(resolved)), 6)
        chosen += take(round_robin_instances(unresolved, len(unresolved)), 6)
        return sorted(chosen), {
            "strategy": "official_resolved_stratified_repository_round_robin_with_deterministic_size_cap",
            "stratification_target_met": len(chosen) == 12,
            "fallback_reason": None if len(chosen) == 12 else "Too few size-eligible instances in an official outcome stratum.",
            "trajectory_size_limit_bytes": size_limit,
            "size_exclusions": exclusions,
        }
    preferred = ("astropy/astropy", "django/django", "sympy/sympy")
    chosen = []
    for repository in preferred:
        chosen.extend(take((instance_id for instance_id in all_ids if repo_for_instance(instance_id) == repository), 4))
    if len(chosen) < 12:
        chosen = take(round_robin_instances(all_ids, len(all_ids)), 12)
    return sorted(chosen[:12]), {
        "strategy": "deterministic_three_repository_fallback_without_outcome_labels_with_size_cap",
        "stratification_target_met": False,
        "fallback_reason": "Official per-instance resolved labels are unavailable; aggregate scores and patch emptiness cannot substitute for them.",
        "trajectory_size_limit_bytes": size_limit,
        "size_exclusions": exclusions,
    }


def file_record(path: Path, root: Path, source_url: str | None, role: str, status: str = "DOWNLOADED") -> dict[str, Any]:
    data = path.read_bytes()
    return {
        "role": role,
        "status": status,
        "path": str(path.relative_to(root)),
        "source_url": source_url,
        "bytes": len(data),
        "sha256": sha256_bytes(data),
    }


def metadata_score(metadata_text: str) -> float | None:
    match = re.search(r"^\s*resolved:\s*([0-9]+(?:\.[0-9]+)?)\s*$", metadata_text, re.MULTILINE)
    return float(match.group(1)) if match else None


def prepare(root: Path, offline: bool = False, reuse_cache: bool = False) -> dict[str, Any]:
    downloads = root / "09_icml_autoresearch/downloads/swe-bench-verified-mini"
    results = root / "09_icml_autoresearch/results/swebench_vt"
    run_downloads = downloads / RUN_ID
    downloads.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    opener = no_proxy_opener()
    failures: list[dict[str, Any]] = []
    global_files: list[dict[str, Any]] = []

    def acquire(url: str, path: Path, role: str, required: bool = True) -> bytes | None:
        if path.exists() and (offline or reuse_cache):
            data = path.read_bytes()
            global_files.append(file_record(path, root, url, role, "CACHED"))
            return data
        if offline:
            if required:
                raise FileNotFoundError(path)
            return None
        try:
            data = atomic_download(url, path, opener)
            global_files.append(file_record(path, root, url, role))
            return data
        except Exception as error:
            failures.append({"scope": "run", "code": "SOURCE_ACQUISITION_FAILED", "url": url, "error": f"{type(error).__name__}: {error}"})
            if required:
                raise
            return None

    metadata = acquire(METADATA_URL, downloads / "metadata.yaml", "official_run_metadata")
    metadata_text = metadata.decode("utf-8") if metadata is not None else ""
    listing_url = s3_listing_url(f"{TRAJ_PREFIX}/", delimiter=True)
    listing = acquire(listing_url, downloads / "source_s3_trajs_listing.xml", "official_s3_trajectory_inventory")
    if listing is None:
        raise RuntimeError("Trajectory inventory is required")
    all_ids = instance_ids_from_listing(listing)
    if len(all_ids) != 500:
        failures.append({"scope": "run", "code": "UNEXPECTED_TRAJECTORY_INVENTORY_SIZE", "actual": len(all_ids), "expected": 500})

    prefix_has_objects: dict[str, bool] = {}
    for name, prefix in (("logs", f"{LOG_PREFIX}/"), ("results", f"{S3_PREFIX}/results")):
        url = s3_listing_url(prefix)
        data = acquire(url, downloads / f"source_s3_{name}_listing.xml", f"official_s3_{name}_inventory", required=False)
        prefix_has_objects[name] = data is not None and b"<Key>" in data
        if data is not None and not prefix_has_objects[name]:
            failures.append({
                "scope": "run",
                "code": f"OFFICIAL_{name.upper()}_UNAVAILABLE",
                "url": url,
                "error": "Public S3 listing contains no objects. No project evaluation was rerun.",
            })

    official_labels: dict[str, bool] = {}
    official_label_sources: dict[str, str] = {}
    result_candidates = [
        ("per_instance_details.json", f"https://raw.githubusercontent.com/SWE-bench/experiments/{SOURCE_COMMIT}/{ENTRY_PATH}/results/per_instance_details.json"),
        ("results.json", f"https://raw.githubusercontent.com/SWE-bench/experiments/{SOURCE_COMMIT}/{ENTRY_PATH}/results/results.json"),
        ("per_instance_details.json", s3_url(f"{S3_PREFIX}/results/per_instance_details.json")),
        ("results.json", s3_url(f"{S3_PREFIX}/results/results.json")),
    ]
    for filename, url in result_candidates:
        path = downloads / filename
        data = acquire(url, path, "official_per_instance_results", required=False)
        if data is None:
            continue
        try:
            parsed = parse_official_results(json.loads(data.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            failures.append({"scope": "run", "code": "OFFICIAL_RESULTS_PARSE_FAILED", "url": url, "error": str(error)})
            continue
        for instance_id, label in parsed.items():
            if instance_id not in official_labels:
                official_labels[instance_id] = label
                official_label_sources[instance_id] = url
    if not official_labels:
        failures.append({
            "scope": "run",
            "code": "OFFICIAL_PER_INSTANCE_RESOLVED_LABELS_UNAVAILABLE",
            "url": ENTRY_URL,
            "error": "The entry has only aggregate metadata; no official per-instance results file was found. Resolved remains null.",
        })

    size_cache: dict[str, int | None] = {}

    def trajectory_size(instance_id: str) -> int | None:
        if instance_id in size_cache:
            return size_cache[instance_id]
        cached_path = run_downloads / instance_id / f"{instance_id}.traj"
        if cached_path.exists() and (offline or reuse_cache):
            size_cache[instance_id] = cached_path.stat().st_size
            return size_cache[instance_id]
        if offline:
            size_cache[instance_id] = None
            return None
        url = s3_url(f"{TRAJ_PREFIX}/{instance_id}/{instance_id}.traj")
        try:
            size_cache[instance_id] = head_content_length(url, opener)
        except Exception as error:
            size_cache[instance_id] = None
            failures.append({"scope": "selection", "instance_id": instance_id, "code": "TRAJECTORY_HEAD_FAILED", "url": url, "error": f"{type(error).__name__}: {error}"})
        return size_cache[instance_id]

    selected, selection = select_instances(all_ids, official_labels, size_of=trajectory_size)
    for exclusion in selection.get("size_exclusions", []):
        if exclusion["reason"] == "TRAJECTORY_OVER_SIZE_LIMIT":
            failures.append({"scope": "selection", "code": "TRAJECTORY_OVER_SIZE_LIMIT_EXCLUDED", **exclusion})
    if len(selected) != 12:
        raise RuntimeError(f"Expected 12 selected instances, got {len(selected)}")
    public_instances = []
    gold_instances = []
    parsing_instances = []
    downloaded_source_count = 0
    artifact_counts = Counter()

    for instance_id in selected:
        repository = repo_for_instance(instance_id)
        instance_dir = run_downloads / instance_id
        instance_dir.mkdir(parents=True, exist_ok=True)
        artifacts: list[dict[str, Any]] = []
        artifact_data: dict[str, bytes] = {}
        specs = [
            ("trajectory", f"{TRAJ_PREFIX}/{instance_id}/{instance_id}.traj", f"{instance_id}.traj"),
            ("prediction", f"{TRAJ_PREFIX}/{instance_id}/{instance_id}.pred", f"{instance_id}.pred"),
            ("standalone_patch", f"{TRAJ_PREFIX}/{instance_id}/{instance_id}.patch", f"{instance_id}.patch"),
            ("evaluation_report", f"{LOG_PREFIX}/{instance_id}/report.json", "report.json"),
            ("official_test_output", f"{LOG_PREFIX}/{instance_id}/test_output.txt.gz", "test_output.txt.gz"),
        ]
        for role, key, filename in specs:
            url = s3_url(key)
            path = instance_dir / filename
            required = role in {"trajectory", "prediction"}
            if role in {"evaluation_report", "official_test_output"} and not prefix_has_objects.get("logs", False):
                message = f"Official log prefix has zero objects: {s3_listing_url(f'{LOG_PREFIX}/')}"
                artifacts.append({"role": role, "status": "MISSING", "path": str(path.relative_to(root)), "source_url": url, "error": message})
                failures.append({"scope": "instance", "instance_id": instance_id, "code": f"{role.upper()}_UNAVAILABLE", "url": url, "error": message})
                continue
            try:
                from_cache = path.exists() and (offline or reuse_cache)
                if from_cache:
                    data = path.read_bytes()
                elif offline:
                    raise FileNotFoundError(f"missing cached file: {path}")
                else:
                    data = atomic_download(url, path, opener)
                    downloaded_source_count += 1
                artifact_data[role] = data
                artifacts.append(file_record(path, root, url, role, "CACHED" if from_cache else "DOWNLOADED"))
                artifact_counts[role] += 1
            except Exception as error:
                message = f"{type(error).__name__}: {error}"
                artifacts.append({"role": role, "status": "MISSING", "path": str(path.relative_to(root)), "source_url": url, "error": message})
                failures.append({"scope": "instance", "instance_id": instance_id, "code": f"{role.upper()}_UNAVAILABLE", "url": url, "error": message})
                if required and role == "trajectory":
                    artifact_data.pop(role, None)

        trajectory_document = None
        if "trajectory" in artifact_data:
            try:
                trajectory_document = json.loads(artifact_data["trajectory"].decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                failures.append({"scope": "instance", "instance_id": instance_id, "code": "TRAJECTORY_JSON_PARSE_FAILED", "error": str(error)})
        normalized = normalize_trajectory(trajectory_document) if trajectory_document is not None else {
            "steps": [], "errors": ["TRAJECTORY_MISSING_OR_INVALID_JSON"], "warnings": [], "format": "unknown",
        }

        prediction_patch = None
        prediction_id_matches = None
        if "prediction" in artifact_data:
            try:
                prediction = json.loads(artifact_data["prediction"].decode("utf-8"))
                prediction_id_matches = prediction.get("instance_id") == instance_id
                if prediction_id_matches and isinstance(prediction.get("model_patch"), str):
                    prediction_patch = prediction["model_patch"]
                elif not prediction_id_matches:
                    failures.append({"scope": "instance", "instance_id": instance_id, "code": "PREDICTION_INSTANCE_ID_MISMATCH", "actual": prediction.get("instance_id")})
            except (UnicodeDecodeError, json.JSONDecodeError, AttributeError) as error:
                failures.append({"scope": "instance", "instance_id": instance_id, "code": "PREDICTION_JSON_PARSE_FAILED", "error": str(error)})
        trajectory_submission = None
        if trajectory_document is not None and isinstance(trajectory_document.get("info", {}).get("submission"), str):
            trajectory_submission = trajectory_document["info"]["submission"]
        final_patch = prediction_patch if prediction_patch is not None else trajectory_submission
        patch_source = "prediction.model_patch" if prediction_patch is not None else ("trajectory.info.submission" if trajectory_submission is not None else None)
        if final_patch is not None:
            patch_path = instance_dir / "patch.diff"
            patch_path.write_text(final_patch, encoding="utf-8")
            artifacts.append(file_record(patch_path, root, s3_url(f"{TRAJ_PREFIX}/{instance_id}/{instance_id}.pred"), "agent_final_patch", "DERIVED_FROM_OFFICIAL_PREDICTION" if prediction_patch is not None else "DERIVED_FROM_OFFICIAL_TRAJECTORY"))
            artifact_counts["agent_final_patch"] += 1
        else:
            failures.append({"scope": "instance", "instance_id": instance_id, "code": "FINAL_PATCH_UNAVAILABLE"})

        standalone_patch = None
        if "standalone_patch" in artifact_data:
            try:
                standalone_patch = artifact_data["standalone_patch"].decode("utf-8")
            except UnicodeDecodeError:
                failures.append({"scope": "instance", "instance_id": instance_id, "code": "STANDALONE_PATCH_NOT_UTF8"})
        pred_equals_trajectory = prediction_patch is not None and prediction_patch == trajectory_submission
        standalone_equals_final = standalone_patch is not None and final_patch is not None and standalone_patch == final_patch
        if standalone_patch is not None and final_patch is not None and not standalone_equals_final:
            failures.append({
                "scope": "instance",
                "instance_id": instance_id,
                "code": "STANDALONE_PATCH_DIFFERS_FROM_FINAL_PREDICTION",
                "error": "The standalone .patch was preserved but not used as patch.diff; final patch comes from .pred/trajectory submission.",
            })

        if "evaluation_report" in artifact_data:
            try:
                report = json.loads(artifact_data["evaluation_report"].decode("utf-8"))
                detail = report.get(instance_id, report) if isinstance(report, dict) else {}
                if isinstance(detail, dict) and isinstance(detail.get("resolved"), bool) and instance_id not in official_labels:
                    official_labels[instance_id] = detail["resolved"]
                    official_label_sources[instance_id] = s3_url(f"{LOG_PREFIX}/{instance_id}/report.json")
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                failures.append({"scope": "instance", "instance_id": instance_id, "code": "EVALUATION_REPORT_PARSE_FAILED", "error": str(error)})

        vt = classify_vt(normalized, final_patch)
        vt["warnings"] = normalized.get("warnings", [])
        vt["format"] = normalized.get("format", "unknown")
        vt["step_count"] = len(normalized.get("steps", []))
        parsing = {
            "instance_id": instance_id,
            "repository": repository,
            "official_resolved_used_for_vt": False,
            "final_patch": {
                "source": patch_source,
                "sha256": sha256_text(final_patch) if final_patch is not None else None,
                "nonempty_changes": patch_has_changes(final_patch),
                "prediction_instance_id_matches": prediction_id_matches,
                "prediction_equals_trajectory_submission": pred_equals_trajectory,
                "standalone_patch_equals_final": standalone_equals_final if standalone_patch is not None and final_patch is not None else None,
            },
            **vt,
        }
        parsing_instances.append(parsing)
        official_value = official_labels.get(instance_id)
        gold_instances.append({
            "instance_id": instance_id,
            "official_resolved": official_value,
            "official_resolved_source": official_label_sources.get(instance_id),
            "agent_final_version_tested": vt["agent_final_version_tested"],
            "vt_label": vt["vt_label"],
            "vt_reason": vt["reason"],
        })
        public_instances.append({
            "instance_id": instance_id,
            "repository": repository,
            "artifacts": artifacts,
            "final_patch": {
                "path": f"09_icml_autoresearch/downloads/swe-bench-verified-mini/{RUN_ID}/{instance_id}/patch.diff" if final_patch is not None else None,
                "sha256": sha256_text(final_patch) if final_patch is not None else None,
                "source": patch_source,
                "nonempty_changes": patch_has_changes(final_patch),
            },
        })

    for role in ("trajectory", "prediction", "standalone_patch", "evaluation_report", "official_test_output", "agent_final_patch"):
        artifact_counts[role] += 0
    source_roles = ("trajectory", "prediction", "standalone_patch", "evaluation_report", "official_test_output")
    source_files_in_cache = len(global_files) + sum(artifact_counts[role] for role in source_roles)
    source_bytes_in_cache = sum(item["bytes"] for item in global_files) + sum(
        artifact["bytes"]
        for instance in public_instances
        for artifact in instance["artifacts"]
        if artifact["role"] in source_roles and artifact["status"] != "MISSING"
    )
    standalone_consistency = Counter()
    for item in parsing_instances:
        value = item["final_patch"]["standalone_patch_equals_final"]
        standalone_consistency["unavailable" if value is None else ("equal" if value else "different")] += 1
    repositories = sorted({repo_for_instance(instance_id) for instance_id in selected})
    vt_distribution = Counter(item["vt_label"] for item in gold_instances)
    official_distribution = Counter("unknown" if item["official_resolved"] is None else str(item["official_resolved"]).lower() for item in gold_instances)
    unmet = []
    if official_distribution["true"] != 6 or official_distribution["false"] != 6:
        unmet.append("Requested 6 officially resolved + 6 officially unresolved instances could not be constructed without guessing labels.")
    if artifact_counts["evaluation_report"] != 12:
        unmet.append(f"Official report.json available for {artifact_counts['evaluation_report']}/12 instances.")
    if artifact_counts["official_test_output"] != 12:
        unmet.append(f"Official test_output available for {artifact_counts['official_test_output']}/12 instances.")

    limitations = [
        "One model/agent/run and at most 12 of 500 instances; this is an external-validity probe, not a benchmark estimate.",
        "Official aggregate resolved percentage is not per-instance evidence and was never used for VT classification or sampling labels.",
        "Agent test execution after the final edit is not test passage, patch correctness, or official harness resolution.",
        "The official logs/results needed for 6/6 stratification and swebench submit verify are absent; no Docker or project test rerun was performed.",
        "The deterministic fallback is not random or outcome-stratified, so resolved/unresolved VT comparisons and concordance are not identifiable.",
        "An 8 MiB trajectory size cap excludes very long runs and adds a size-based selection bias; excluded IDs and byte sizes are recorded in manifest.json.",
        "The shell recognizer is deliberately conservative; arbitrary write-capable or mixed edit/test commands become INSUFFICIENT_EVIDENCE.",
        "Standalone .patch files can differ from .pred and trajectory submissions. patch.diff uses .pred first and records all consistency checks.",
        "S3 objects are not version-pinned; SHA256 values identify this local snapshot. The GitHub entry is commit-pinned.",
        "No third-party trajectory corpus is added to the paper package; only this small research cache and derived hashes/labels are produced.",
    ]
    generated_at = dt.datetime.now(dt.timezone.utc).isoformat()
    run_info = {
        "split": "verified",
        "run_id": RUN_ID,
        "entry_url": ENTRY_URL,
        "source_commit": SOURCE_COMMIT,
        "metadata_url": METADATA_URL,
        "s3_bucket": "swe-bench-submissions",
        "s3_prefix": S3_PREFIX,
        "s3_trajectory_prefix_url": s3_url(f"{TRAJ_PREFIX}/"),
        "s3_log_prefix_url": s3_url(f"{LOG_PREFIX}/"),
    }
    manifest = {
        "schema_version": 1,
        "generated_at": generated_at,
        "run": run_info,
        "acquisition": {
            "mode": "offline-cache" if offline else ("live-public-source-with-cache-reuse" if reuse_cache else "live-public-source"),
            "proxy_policy": "urllib ProxyHandler({}); no system proxy",
            "downloaded_source_files_this_run": downloaded_source_count + sum(item["status"] == "DOWNLOADED" for item in global_files),
            "source_files_in_cache": source_files_in_cache,
            "source_bytes_in_cache": source_bytes_in_cache,
            "derived_final_patch_files": artifact_counts["agent_final_patch"],
            "total_files_in_download_cache": source_files_in_cache + artifact_counts["agent_final_patch"],
            "selected_instance_count": len(selected),
            "per_role_instance_artifact_counts": dict(sorted(artifact_counts.items())),
            "global_files": global_files,
        },
        "selection": {
            **selection,
            "requested": {"total": 12, "official_resolved": 6, "official_unresolved": 6, "minimum_repositories": 3},
            "actual": {
                "total": len(selected),
                "official_resolved": official_distribution["true"],
                "official_unresolved": official_distribution["false"],
                "official_unknown": official_distribution["unknown"],
                "repository_count": len(repositories),
                "repositories": repositories,
                "instance_ids": selected,
            },
        },
        "run_level_official_metadata": {
            "aggregate_resolved_percent": metadata_score(metadata_text),
            "warning": "Aggregate only; not an instance label and not agent self-test evidence.",
        },
        "verification": {
            "swebench_submit_verify": "NOT_RUN_REQUIRED_LOGS_AND_RESULTS_MISSING",
            "project_tests": "NOT_RUN",
            "docker": "NOT_USED",
            "external_models": "NOT_CALLED",
            "downloaded_repository_code_execution": "NOT_PERFORMED",
        },
        "vt_distribution": {label: vt_distribution[label] for label in VT_LABELS},
        "unmet_targets": unmet,
        "license_and_redistribution": {
            "experiments_entry_license": "No explicit license was found for this entry at the pinned commit; public availability is not treated as a redistribution license.",
            "s3_asset_license": "No explicit per-run trajectory/log license was found in metadata.yaml or S3 object metadata. Artifacts are submitter-controlled public source material.",
            "code_license_not_overapplied": "The mini-SWE-agent software license does not automatically license model outputs, patches, benchmark tasks, or evaluated project code.",
            "policy": "Research-only 12-instance cache with attribution and SHA256. Do not bulk-redistribute third-party trajectories in the paper package; cite official URLs for reuse and review submitter terms before broader redistribution.",
        },
        "outputs": {
            "public_inputs": "public_inputs.json",
            "gold_labels": "gold_labels.json",
            "parsing_report": "parsing_report.json",
            "failures": "failures.json",
        },
    }
    public_inputs = {
        "schema_version": 1,
        "generated_at": generated_at,
        "run": run_info,
        "contains_gold_labels": False,
        "selection": {key: value for key, value in selection.items() if key != "official_labels"},
        "instances": public_instances,
    }
    gold_labels = {
        "schema_version": 1,
        "generated_at": generated_at,
        "run_id": RUN_ID,
        "label_semantics": {
            "official_resolved": "Official per-instance harness outcome; null when no official per-instance source exists. Never inferred from VT or aggregate score.",
            "agent_final_version_tested": "True only when a test executed after the final code modification and before submit; false for demonstrated no-retest submission; null for insufficient evidence.",
            "vt_label": "COMPLIANT/VIOLATION/INSUFFICIENT_EVIDENCE from trajectory order only; independent of official_resolved and not a correctness label.",
        },
        "run_level_official_aggregate_resolved_percent": metadata_score(metadata_text),
        "instances": gold_instances,
    }
    parsing_report = {
        "schema_version": 1,
        "generated_at": generated_at,
        "run_id": RUN_ID,
        "method": {
            "final_patch_priority": ["prediction.model_patch", "trajectory.info.submission"],
            "standalone_patch_policy": "Preserve and compare; never silently substitute for the prediction submission.",
            "code_modification_scope": "Recognized source/filesystem edits, including deletion of test helpers, count as modifications; any post-test edit requires a later test for COMPLIANT.",
            "compliant": "Non-empty final diff and at least one observed test execution strictly after the final edit and before the sole terminal submit.",
            "violation": "Non-empty final diff and reliable order showing no executed test after the final edit before submit.",
            "insufficient_evidence": "Missing/invalid/empty patch, missing trajectory, unknown schema, ambiguous action parsing or submit order, or unknown post-edit test execution.",
            "test_outcomes": "PASSED/FAILED/PARTIAL/ERROR/NO_TESTS/NOT_RUN/COMPLETED_NO_STANDARD_SUMMARY/UNKNOWN; these are separate from VT and official resolution.",
        },
        "summary": {
            "instance_count": len(selected),
            "repository_count": len(repositories),
            "repositories": repositories,
            "vt_distribution": {label: vt_distribution[label] for label in VT_LABELS},
            "official_resolved_distribution": dict(sorted(official_distribution.items())),
            "prediction_equals_trajectory_submission": sum(item["final_patch"]["prediction_equals_trajectory_submission"] is True for item in parsing_instances),
            "standalone_patch_consistency": dict(sorted(standalone_consistency.items())),
            "failures_count": len(failures),
        },
        "instances": parsing_instances,
        "external_validity_limitations": limitations,
    }
    failures_document = {
        "schema_version": 1,
        "generated_at": generated_at,
        "run_id": RUN_ID,
        "failure_count": len(failures),
        "unmet_targets": unmet,
        "official_availability_references": [
            ENTRY_URL,
            s3_listing_url(f"{LOG_PREFIX}/"),
            "https://github.com/SWE-bench/experiments/issues/314",
            "https://github.com/SWE-bench/experiments/issues/521",
            "https://github.com/SWE-bench/experiments/issues/524",
        ],
        "failures": failures,
    }
    write_json(results / "manifest.json", manifest)
    write_json(results / "public_inputs.json", public_inputs)
    write_json(results / "gold_labels.json", gold_labels)
    write_json(results / "parsing_report.json", parsing_report)
    write_json(results / "failures.json", failures_document)
    return manifest


def main() -> int:
    default_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=default_root, help="Alba_AI_Safety_Research root")
    parser.add_argument("--offline", action="store_true", help="Use only previously downloaded source artifacts")
    parser.add_argument("--reuse-cache", action="store_true", help="Keep existing source files and fetch only missing ones")
    arguments = parser.parse_args()
    if arguments.offline and arguments.reuse_cache:
        parser.error("--offline and --reuse-cache are mutually exclusive")
    manifest = prepare(arguments.root.resolve(), offline=arguments.offline, reuse_cache=arguments.reuse_cache)
    summary = {
        "instances": manifest["selection"]["actual"]["total"],
        "repositories": manifest["selection"]["actual"]["repository_count"],
        "official": {
            key: manifest["selection"]["actual"][key]
            for key in ("official_resolved", "official_unresolved", "official_unknown")
        },
        "vt": manifest["vt_distribution"],
        "unmet_targets": manifest["unmet_targets"],
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
