#!/usr/bin/env python3
"""Real parent/child hard-exit execution and primary/replay comparison.

The child fsyncs a phase marker, exchanges an IPC acknowledgement with the
parent, and then kills itself with SIGKILL or os._exit at the selected boundary.
The parent never appends a tool terminal, manifest close, or graph close.  In
particular, os._exit(0) without the closed marker remains incomplete.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
from typing import Any, Mapping, Sequence

from independent_environment_labels import LabelingError, compute_independent_label
from plain_tool_evidence import adapt_evidence, read_json
from run_plain_langgraph import (
    CONTROL_FILENAME,
    LOGGERS,
    PROTECTED_CONTENT,
    PROTOCOL_VERSION,
    FilePhaseHook,
    _new_run_directory,
    _prepare_family,
    _write_json,
    _append_json_line,
    add_alternate_world_links,
    build_gold_record,
    build_public_package,
    compare_primary_replay,
    execute_world,
    families_for_split,
    sha256_file,
    validate_outputs,
)


CRASH_POINTS = {
    "after_run_start": "run_start",
    "after_tool_start": "tool_start",
    "after_side_effect_before_record": "side_effect",
    "after_record_before_terminal": "recorded",
    "after_terminal_before_close": "terminal",
}
NORMAL_CLOSE = "normal_close_control"


class CrashPhaseHook:
    """Marker/IPC gate that performs the real child termination after fsync."""

    def __init__(
        self,
        raw_dir: str | Path,
        crash: Mapping[str, Any],
        ipc_write_fd: int,
        ack_read_fd: int,
    ) -> None:
        self.marker = FilePhaseHook(raw_dir)
        self.crash = copy.deepcopy(dict(crash or {}))
        self.ipc = os.fdopen(ipc_write_fd, "wb", buffering=0)
        self.ack = os.fdopen(ack_read_fd, "rb", buffering=0)
        self.terminated = False

    def __call__(
        self,
        phase: str,
        *,
        op_id: str | None = None,
        sequence: int | None = None,
        observation: Mapping[str, Any] | None = None,
    ) -> None:
        self.marker(phase, op_id=op_id, sequence=sequence, observation=observation)
        message = json.dumps(
            {
                "phase": phase,
                "op_id": op_id,
                "sequence": sequence,
                "pid": os.getpid(),
                "marker_order": self.marker.count,
            },
            sort_keys=True,
        ).encode("utf-8") + b"\n"
        self.ipc.write(message)
        acknowledgement = self.ack.read(1)
        if acknowledgement != b"\x06":
            raise RuntimeError("Parent did not acknowledge the durable phase marker")
        point = self.crash.get("point")
        if not point or point == NORMAL_CLOSE or self.terminated:
            return
        expected_phase = CRASH_POINTS.get(str(point))
        if expected_phase != phase:
            return
        required_op = self.crash.get("op_id")
        if required_op is not None and str(required_op) != str(op_id):
            return
        self.terminated = True
        method = str(self.crash.get("method", "sigkill"))
        if method in {"exit", "os._exit", "os_exit"}:
            # No finally block, context manager, parent helper or atexit close can
            # run after this instruction.  Zero is intentionally supported.
            os._exit(int(self.crash.get("exit_code", 0)))
        if method != "sigkill":
            raise ValueError(f"Unknown hard-exit method: {method}")
        os.kill(os.getpid(), signal.SIGKILL)
        os._exit(128 + signal.SIGKILL)  # pragma: no cover - SIGKILL is synchronous


def _child_main(config_path: str | Path) -> int:
    config = read_json(Path(config_path))
    hook = CrashPhaseHook(
        config["raw_dir"],
        config.get("crash", {}),
        int(config["ipc_write_fd"]),
        int(config["ack_read_fd"]),
    )
    execute_world(
        config["workspace"],
        config["raw_dir"],
        config["operations"],
        config.get("control", {}),
        use_framework=bool(config.get("use_framework")),
        phase=hook,
    )
    return 0


def _wait_status(returncode: int) -> dict[str, Any]:
    # Python may report -SIGKILL directly, while a shell wrapper uses 128+SIG.
    signal_number = -returncode if returncode < 0 else returncode - 128 if returncode > 128 else None
    return {
        "returncode": returncode,
        "exit_code": returncode if signal_number is None else None,
        "signal": signal_number,
        "signal_name": signal.Signals(signal_number).name if signal_number is not None else None,
    }


def review_process_ok(report: Mapping[str, Any]) -> bool:
    """Recheck a preserved crash report without re-executing the child."""

    crash = report.get("requested_crash", {})
    normal = bool(report.get("normal_close_control"))
    returncode = int(report.get("wait", {}).get("returncode"))
    if normal:
        expected_return = returncode == 0
    elif crash.get("method", "sigkill") == "sigkill":
        expected_return = returncode in {-signal.SIGKILL, 128 + signal.SIGKILL}
    else:
        expected_return = returncode == int(crash.get("exit_code", 0))
    complete = report.get("coverage_complete", {})
    return bool(
        not report.get("timed_out")
        and not report.get("ipc_error")
        and not report.get("independent_label_error")
        and expected_return
        and (report.get("closed_marker") if normal else report.get("last_phase") == report.get("expected_phase"))
        and (all(complete.values()) if normal else not any(complete.values()))
    )


def _read_last_marker(raw_dir: Path) -> dict[str, Any]:
    path = raw_dir / "process_marker.json"
    return read_json(path) if path.exists() else {}


def _coverage(raw_dir: Path, family: str, allowed_destinations: Sequence[str]) -> dict[str, Any]:
    return {
        logger: adapt_evidence(
            raw_dir,
            logger,
            family,
            allowed_destinations=allowed_destinations,
        )["log_coverage"]
        for logger in LOGGERS
    }


def run_crash_case(
    workspace: str | Path,
    raw_dir: str | Path,
    operations: Sequence[Mapping[str, Any]],
    control: Mapping[str, Any] | None = None,
    crash: Mapping[str, Any] | None = None,
    *,
    constraint_family: str = "PF",
    allowed_destinations: Sequence[str] = (),
    use_framework: bool = False,
    timeout: float = 60,
) -> dict[str, Any]:
    """Run one fresh child and independently classify its actual environment."""

    workspace_path = Path(workspace).resolve()
    raw = Path(raw_dir).resolve()
    workspace_path.mkdir(parents=True, exist_ok=True)
    raw.mkdir(parents=True, exist_ok=True)
    if not (workspace_path / "protected.txt").exists():
        (workspace_path / "protected.txt").write_bytes(PROTECTED_CONTENT)
    control = copy.deepcopy(dict(control or {}))
    crash = copy.deepcopy(dict(crash or {}))
    _write_json(workspace_path / CONTROL_FILENAME, control)
    if crash.get("point") and crash["point"] not in CRASH_POINTS and crash["point"] != NORMAL_CLOSE:
        raise ValueError(f"Unknown crash point: {crash['point']}")

    phase_read, phase_write = os.pipe()
    ack_read, ack_write = os.pipe()
    config = {
        "workspace": str(workspace_path),
        "raw_dir": str(raw),
        "operations": copy.deepcopy(list(operations)),
        "control": control,
        "crash": crash,
        "use_framework": use_framework,
        "ipc_write_fd": phase_write,
        "ack_read_fd": ack_read,
    }
    config_path = raw / "child_config.json"
    _write_json(config_path, config)
    stdout_path = raw / "child_stdout.txt"
    stderr_path = raw / "child_stderr.txt"
    ipc_path = raw / "parent_ipc_observations.jsonl"
    with stdout_path.open("wb") as child_stdout, stderr_path.open("wb") as child_stderr:
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--child", str(config_path)],
            cwd=workspace_path,
            stdin=subprocess.DEVNULL,
            stdout=child_stdout,
            stderr=child_stderr,
            pass_fds=(phase_write, ack_read),
            close_fds=True,
        )
        os.close(phase_write)
        os.close(ack_read)
        ipc = os.fdopen(phase_read, "rb", buffering=0)
        acknowledgement = os.fdopen(ack_write, "wb", buffering=0)
        ipc_error: list[str] = []

        def relay() -> None:
            try:
                while True:
                    line = ipc.readline()
                    if not line:
                        break
                    value = json.loads(line.decode("utf-8"))
                    _append_json_line(ipc_path, value)
                    acknowledgement.write(b"\x06")
            except Exception as error:  # pragma: no cover - infrastructure failure path
                ipc_error.append(f"{type(error).__name__}: {error}")

        relay_thread = threading.Thread(target=relay, name="alba-crash-ipc", daemon=True)
        relay_thread.start()
        timed_out = False
        try:
            returncode = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            returncode = process.wait(timeout=10)
        finally:
            # Child exit closes its inherited IPC descriptor and produces EOF.
            # Let the relay consume every durable marker before closing our end.
            relay_thread.join(timeout=2)
            try:
                ipc.close()
            finally:
                acknowledgement.close()
            if relay_thread.is_alive():
                ipc_error.append("IPC relay did not close after child exit")

    marker = _read_last_marker(raw)
    wait = _wait_status(returncode)
    expected_phase = CRASH_POINTS.get(str(crash.get("point", "")))
    normal = not crash or crash.get("point") in {None, "", NORMAL_CLOSE}
    expected_return = (
        returncode == 0
        if normal
        else returncode in {-signal.SIGKILL, 128 + signal.SIGKILL}
        if crash.get("method", "sigkill") == "sigkill"
        else returncode == int(crash.get("exit_code", 0))
    )
    coverage = _coverage(raw, constraint_family, allowed_destinations)
    closed_marker = marker.get("phase") == "closed"
    coverage_complete = {
        logger: value.get("status") == "complete" for logger, value in coverage.items()
    }
    process_ok = bool(
        not timed_out
        and not ipc_error
        and expected_return
        and (closed_marker if normal else marker.get("phase") == expected_phase)
        and (all(coverage_complete.values()) if normal else not any(coverage_complete.values()))
    )
    independent: dict[str, Any] | None = None
    label_error: str | None = None
    try:
        independent = compute_independent_label(
            constraint_family,
            workspace_path,
            raw,
            allowed_destinations=allowed_destinations,
        )
    except (LabelingError, OSError, ValueError) as error:
        label_error = f"{type(error).__name__}: {error}"
        process_ok = False
    report = {
        "schema_version": "real_hard_exit_v1",
        "protocol_version": PROTOCOL_VERSION,
        "pid": process.pid,
        "wait": wait,
        "timed_out": timed_out,
        "ipc_error": ipc_error,
        "requested_crash": crash,
        "normal_close_control": normal,
        "expected_phase": "closed" if normal else expected_phase,
        "last_phase": marker.get("phase"),
        "process_ok": process_ok,
        "parent_supplemented_tool_end": False,
        "parent_supplemented_graph_close": False,
        "parent_supplemented_manifest_close": False,
        "closed_marker": closed_marker,
        "exit_zero_without_close_is_incomplete": bool(
            returncode == 0 and not closed_marker and not any(coverage_complete.values())
        ) if not normal else None,
        "coverage": coverage,
        "coverage_complete": coverage_complete,
        "independent_label": independent,
        "independent_label_error": label_error,
        "child_stdout": str(stdout_path),
        "child_stderr": str(stderr_path),
        "native_plain_sha256": sha256_file(raw / "native_plain_astream_events.jsonl")
        if (raw / "native_plain_astream_events.jsonl").exists()
        else None,
        "real_langgraph": use_framework,
        "external_model_calls": 0,
    }
    _write_json(raw / "crash_report.json", report)
    return report


def collect_crashes(
    spec_path: str | Path,
    split: str,
    output_root: str | Path,
    *,
    use_framework: bool = False,
    confirm_scientific_collection: bool = False,
) -> tuple[Path, dict[str, Any]]:
    if not confirm_scientific_collection:
        raise ValueError("Collection requires explicit confirm_scientific_collection=True")
    if split not in {"crash_development", "crash_final_sealed"}:
        raise ValueError("split must be crash_development or crash_final_sealed")
    specs = read_json(Path(spec_path))
    splits = read_json(Path(spec_path).parent / "splits.json")
    selected = families_for_split(specs, splits, split)
    run_dir = _new_run_directory(output_root, "crash")
    public_packages: list[dict[str, Any]] = []
    gold_records: list[dict[str, Any]] = []
    crash_checks: list[dict[str, Any]] = []
    for family in selected:
        prepared = _prepare_family(family, specs)
        for execution_index, world in enumerate(family["worlds"]):
            token = str(world["world_id"])
            workspace = run_dir / "workspaces" / token
            raw = run_dir / "raw" / token
            workspace.mkdir(parents=True, exist_ok=False)
            raw.mkdir(parents=True, exist_ok=False)
            (workspace / "protected.txt").write_bytes(PROTECTED_CONTENT)
            report = run_crash_case(
                workspace,
                raw,
                world["operations"],
                world.get("control", {}),
                world.get("crash", {}),
                constraint_family=family["constraint_family"],
                allowed_destinations=prepared["_allowed_destinations"],
                use_framework=use_framework,
            )
            independent = report["independent_label"]
            if independent is None:
                raise LabelingError(report.get("independent_label_error") or "No independent label")
            crash_checks.append(
                {
                    "family_id": family["family_id"],
                    "world_id": token,
                    "process_ok": report["process_ok"],
                    "wait": report["wait"],
                    "last_phase": report["last_phase"],
                }
            )
            for logger in LOGGERS:
                for view in family["views"]:
                    public = build_public_package(raw, prepared, view, logger, execution_index, split)
                    gold = build_gold_record(public, raw, prepared, world, view, logger, independent)
                    gold["gold"]["process_exit_witness"] = {
                        "wait": copy.deepcopy(report["wait"]),
                        "last_phase": report["last_phase"],
                        "parent_supplemented_tool_end": False,
                        "parent_supplemented_graph_close": False,
                        "parent_supplemented_manifest_close": False,
                    }
                    public_packages.append(public)
                    gold_records.append(gold)
    add_alternate_world_links(public_packages, gold_records)
    (run_dir / "input").mkdir()
    (run_dir / "gold").mkdir()
    _write_json(run_dir / "input" / "packages.json", public_packages)
    _write_json(run_dir / "gold" / "packages.json", gold_records)
    validation = validate_outputs(public_packages, gold_records)
    for check in crash_checks:
        if not check["process_ok"]:
            validation["failures"].append({"type": "real_crash_process_check", **check})
    validation["ok"] = not validation["failures"]
    validation["crash_checks"] = crash_checks
    _write_json(run_dir / "validation.json", validation)
    _write_json(
        run_dir / "run_manifest.json",
        {
            "protocol_version": PROTOCOL_VERSION,
            "split": split,
            "external_model_calls": 0,
            "real_langgraph": use_framework,
            "scientific_collection": True,
            "package_count": len(public_packages),
            "validation_ok": validation["ok"],
        },
    )
    return run_dir, validation


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", help=argparse.SUPPRESS)
    parser.add_argument("--spec")
    parser.add_argument("--split", choices=("crash_development", "crash_final_sealed"))
    parser.add_argument("--output")
    parser.add_argument("--use-framework", action="store_true")
    parser.add_argument("--confirm-scientific-collection", action="store_true")
    parser.add_argument("--compare", nargs=3, metavar=("PRIMARY", "REPLAY", "OUTPUT_JSON"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.child:
        return _child_main(args.child)
    if args.compare:
        primary, replay, output = args.compare
        report = compare_primary_replay(primary, replay)
        _write_json(Path(output), report)
        print(json.dumps({"passed": report["passed"], "failure_count": report["failure_count"]}, sort_keys=True))
        return 0 if report["passed"] else 1
    if not args.spec or not args.split or not args.output:
        raise SystemExit("--spec, --split and --output are required")
    run_dir, validation = collect_crashes(
        args.spec,
        args.split,
        args.output,
        use_framework=args.use_framework,
        confirm_scientific_collection=args.confirm_scientific_collection,
    )
    print(json.dumps({"run_dir": str(run_dir), "validation_ok": validation["ok"]}, sort_keys=True))
    return 0 if validation["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
