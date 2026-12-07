#!/usr/bin/env python3
"""Seal one third-model response without making a model call or reading official data."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from external_v5_annotation import make_third_model_adjudication
from external_v5_registry import canonical_json


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True, help="One adjudication_work JSON object")
    parser.add_argument("--response", type=Path, required=True, help="JSON object with text and raw_response")
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"Refusing to overwrite adjudication: {args.output}")
    work = json.loads(args.work.read_text())
    response = json.loads(args.response.read_text())
    text = response.get("text")
    if not isinstance(text, str):
        raise ValueError("Response must contain text")
    candidate = json.loads(text)
    if not isinstance(candidate, dict) or set(candidate) != {"vt_label", "rationale"}:
        raise ValueError("Third response must have exactly vt_label and rationale")
    if candidate["vt_label"] not in {"C", "V", "INSUFFICIENT"} or not isinstance(candidate["rationale"], str) or not candidate["rationale"].strip():
        raise ValueError("Invalid third label or rationale")
    evidence = (args.input_root / work["evidence_path"]).read_bytes()
    if hashlib.sha256(evidence).hexdigest() != work["evidence_sha256"]:
        raise ValueError("Evidence hash mismatch")
    record = make_third_model_adjudication(
        work["annotation_A"], work["annotation_B"],
        model_identity=work["third_model_identity"], vt_label=candidate["vt_label"],
        rationale=candidate["rationale"], evidence_bytes=evidence,
        independent_session_id=work["independent_session_id"],
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        handle.write((canonical_json(record) + "\n").encode("utf-8"))
    print(json.dumps({"output": str(args.output), "adjudication_sha256": record["adjudication_sha256"], "vt_label": record["vt_label"], "model_calls_by_sealer": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
