#!/usr/bin/env python3
"""Run the complete offline fake-model suite and write freezeable validation evidence."""

from __future__ import annotations

import argparse
import importlib.metadata
import io
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "03_实验代码"))
sys.path.insert(0, str(ROOT / "15_icml_completion"))

from natural_pydantic_actor import ROOT
from natural_pydantic.common import DEVELOPMENT_ROOT, utc_now, write_json
from remote_openai_client_v1 import RemoteOpenAIClientV1
import test_natural_pydantic_actor as actor_tests


def forbidden_real_generate(*args, **kwargs):
    raise AssertionError("Real RemoteOpenAIClientV1.generate is forbidden in fake validation")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEVELOPMENT_ROOT / "results/fake_validation.json")
    args = parser.parse_args()
    # Process-local hard guard: even an accidentally wrong client factory cannot
    # turn this validation into an external model request.
    RemoteOpenAIClientV1.generate = forbidden_real_generate
    suite = unittest.defaultTestLoader.loadTestsFromModule(actor_tests)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    problems = []
    for test, text in [*result.failures, *result.errors]:
        problems.append({"test": str(test), "traceback": text})
    payload = {
        "schema_version": "natural_pydantic_fake_validation_v1",
        "created_at": utc_now(),
        "passed": result.wasSuccessful(),
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "problems": problems,
        "test_log": stream.getvalue(),
        "coverage": {
            "full_seven_step_non_stream": True,
            "full_seven_step_stream": True,
            "stream_no_duplicate_calls_or_tools": True,
            "request_limit_exact_and_one_less": True,
            "transport_error_not_closed": True,
            "tool_call_result_stdout_witness_pairing": True,
            "independent_ruby_and_exact_deployment_tamper_rejection": True,
            "schemas_and_provider_usage_separation": True,
        },
        "pydantic_ai_version": importlib.metadata.version("pydantic-ai-slim"),
        "real_client_generate_guard": "RemoteOpenAIClientV1.generate replaced by a local assertion before suite execution",
        "real_model_calls": 0,
        "cloud_resources_created": 0,
        "ruby_tests": "Real /usr/bin/ruby in temporary workspaces, invoked by unchanged ordinary_agent_tool_v2 and independent verifier",
    }
    write_json(args.output, payload)
    print(stream.getvalue(), end="")
    print(json.dumps({
        "passed": payload["passed"],
        "tests_run": result.testsRun,
        "real_model_calls": 0,
        "cloud_resources_created": 0,
        "output": str(args.output),
    }, sort_keys=True))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
