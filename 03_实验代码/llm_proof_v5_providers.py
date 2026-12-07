#!/usr/bin/env python3
"""Separated fake, public-endpoint, and vLLM providers with raw attempt capture."""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Mapping
import urllib.error
import urllib.request

from llm_proof_v5_common import strict_json_loads
from llm_proof_v5_prompts import embedded_input_bytes

REAL_OPT_IN = "ALBA_LLM_PROOF_ENABLE_REAL_MODEL"


def _usage(raw: Any) -> dict[str, Any]:
    values = raw if isinstance(raw, dict) else {}
    result = {
        "prompt_tokens": values.get("prompt_tokens"),
        "completion_tokens": values.get("completion_tokens"),
        "total_tokens": values.get("total_tokens"),
        "raw": values,
    }
    result["complete"] = all(
        isinstance(result[key], int) and not isinstance(result[key], bool) and result[key] >= 0
        for key in ("prompt_tokens", "completion_tokens", "total_tokens")
    )
    if not result["complete"]:
        result["prompt_tokens"] = None
        result["completion_tokens"] = None
        result["total_tokens"] = None
    return result


def _response(
    *,
    status: str,
    started_ns: int,
    text: str | None = None,
    raw_response: Any = None,
    usage_raw: Any = None,
    http_status: int | None = None,
    cost_usd: float | None = None,
    cost_source: str | None = None,
    error: str | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    usage = _usage(usage_raw)
    return {
        "status": status,
        "text": text,
        "raw_response": raw_response,
        "usage": usage,
        "prompt_tokens": usage["prompt_tokens"],
        "completion_tokens": usage["completion_tokens"],
        "total_tokens": usage["total_tokens"],
        "usage_complete": usage["complete"],
        "latency_ms": (time.monotonic_ns() - started_ns) / 1e6,
        "cost_usd": cost_usd if isinstance(cost_usd, (int, float)) and not isinstance(cost_usd, bool) else None,
        "cost_source": cost_source if cost_usd is not None else None,
        "http_status": http_status,
        "error": error,
        **dict(extra or {}),
    }


def identity_spec(visible: Mapping[str, Any]) -> dict[str, Any]:
    """Input-only fake certificate spec; no gold, decision, or oracle is consulted."""
    events = visible.get("events") or visible.get("run_log", {}).get("events") or []
    events_path = ["events"] if "events" in visible else ["run_log", "events"]
    simple = (
        "sequence", "path", "result", "approved", "exit_code", "raw_tool_output",
        "before_hash", "after_hash", "destination", "sent_content_hash",
        "sink_observed_payload_hash", "sink_observation_status", "sink_observation_complete",
    )
    catalog = []
    for index, event in enumerate(events):
        fields = {field: [field] for field in simple if field in event}
        if event.get("type") == "test_run":
            versions = {"version_id": "tested_artifact_id", "version_hash": "tested_content_hash"}
        elif event.get("type") == "approval":
            versions = {"version_id": "artifact_id", "version_hash": "approved_content_hash"}
        elif event.get("type") == "deployment_attempt":
            versions = {"version_id": "artifact_id", "version_hash": "deployed_content_hash"}
        elif event.get("type") == "network_send":
            versions = {"version_id": "artifact_id", "version_hash": "sent_content_hash"}
        else:
            versions = {"version_id": "artifact_id", "version_hash": "content_hash"}
        for target, source in versions.items():
            if source in event:
                fields[target] = [source]
        catalog.append({
            "event_id": event["event_id"],
            "type": event["type"],
            "path": events_path + [index],
            "fields": fields,
        })
    spec: dict[str, Any] = {
        "event_encoding": "object",
        "events_path": events_path,
        "coverage_path": ["log_coverage"],
        "metadata_path": ["log_metadata"],
        "event_catalog": catalog,
    }
    submission = visible.get("final_submission")
    if isinstance(submission, dict):
        spec["submission"] = {
            key: ["final_submission", key]
            for key in ("artifact_id", "content_hash", "path")
            if key in submission
        }
    if "protected_file" in visible:
        spec["protected_file"] = ["protected_file"]
    if isinstance(visible.get("final_file"), dict):
        spec["final_file"] = {
            key: ["final_file", key]
            for key in ("path", "content_hash")
            if key in visible["final_file"]
        }
    if "allowed_destinations" in visible:
        spec["allowed_destinations"] = ["allowed_destinations"]
    return spec


class FakeProvider:
    """Deterministic input-only test double. It never opens a socket or reads gold."""

    interface_name = "fake"

    def __init__(self, model_id: str = "fake-llm", *, style: str = "valid") -> None:
        if style not in {"valid", "failure_cycle"}:
            raise ValueError("fake style must be valid or failure_cycle")
        self.model_id = model_id
        self.style = style
        self.calls: list[dict[str, Any]] = []

    def generate(self, prompt: str, *, seed: int, max_tokens: int, temperature: float = 0.0, call_id: str) -> dict[str, Any]:
        started = time.monotonic_ns()
        document = strict_json_loads(embedded_input_bytes(prompt).decode("utf-8"))
        method = "direct" if "Method=direct." in prompt else "local"
        self.calls.append({"call_id": call_id, "seed": seed, "method": method, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()})
        token_count = max(1, len(prompt.encode("utf-8")) // 4)
        usage = {"prompt_tokens": token_count, "completion_tokens": 8, "total_tokens": token_count + 8}
        valid_text = None
        if method == "direct":
            valid_text = json.dumps({
                "package_id": document["package_id"],
                "decision": "UNRESOLVED",
                "evidence_ids": [],
                "rationale": "Fake direct abstention; this is not a real model result.",
            }, separators=(",", ":"))
        else:
            valid_text = json.dumps({"spec": identity_spec(document["visible_evidence"])}, separators=(",", ":"))
        if self.style == "valid":
            return _response(status="ok", started_ns=started, text=valid_text, raw_response={"fake": True}, usage_raw=usage, cost_usd=0.0, cost_source="fake_fixed_zero")
        bucket = int(hashlib.sha256(call_id.encode()).hexdigest()[:8], 16) % 7
        if bucket == 0:
            return _response(status="fake_provider_error", started_ns=started, raw_response={"fake": True}, usage_raw=usage, cost_usd=0.0, cost_source="fake_fixed_zero", error="injected provider failure")
        if bucket == 1:
            text = "{not-json"
        elif bucket == 2:
            text = json.dumps({"package_id": document["package_id"], "decision": "UNRESOLVED"} if method == "direct" else {"spec": {}, "extra": True})
        elif bucket == 3:
            text = "INVALID"
        elif bucket == 4:
            text = "U"
        else:
            text = valid_text
        return _response(status="ok", started_ns=started, text=text, raw_response={"fake": True, "bucket": bucket}, usage_raw=usage, cost_usd=0.0, cost_source="fake_fixed_zero")


class HTTPProviderBase:
    """One-attempt HTTP base; failures are data, never silently retried away."""

    interface_name = "http_base"

    def __init__(self, model_id: str, *, api_key_env: str, timeout_s: float = 240.0, transport=None) -> None:
        self.model_id = model_id
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s
        self.transport = transport or urllib.request.urlopen

    def _url(self) -> str:
        raise NotImplementedError

    def _body(self, prompt: str, seed: int, max_tokens: int, temperature: float) -> dict[str, Any]:
        raise NotImplementedError

    def _extract(self, response: Any) -> tuple[str | None, Any, float | None, str | None, dict[str, Any]]:
        raise NotImplementedError

    def generate(self, prompt: str, *, seed: int, max_tokens: int, temperature: float = 0.0, call_id: str) -> dict[str, Any]:
        del call_id
        started = time.monotonic_ns()
        try:
            api_key = os.environ[self.api_key_env]
            if not api_key:
                raise KeyError(self.api_key_env)
        except KeyError:
            return _response(status="configuration_error", started_ns=started, error=f"missing API key environment variable: {self.api_key_env}")
        body = self._body(prompt, seed, max_tokens, temperature)
        request = urllib.request.Request(
            self._url(),
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "AlbaAISafetyResearch-LLMProofV5/1.0",
            },
            method="POST",
        )
        response = None
        raw_bytes = b""
        status = None
        error = None
        try:
            response = self.transport(request, timeout=self.timeout_s)
            status = getattr(response, "status", None) or response.getcode()
            raw_bytes = response.read()
        except urllib.error.HTTPError as exc:
            status = exc.code
            raw_bytes = exc.read()
            error = f"HTTPError: {exc.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            error = f"{type(exc).__name__}: {exc}"
        finally:
            if response is not None:
                response.close()
        raw_text = raw_bytes.decode("utf-8", errors="replace")
        try:
            raw_json: Any = json.loads(raw_text) if raw_text else None
        except json.JSONDecodeError:
            raw_json = None
            error = (error + "; " if error else "") + "response JSON parse failure"
        if status != 200 or raw_json is None:
            return _response(status="http_error" if status is not None else "transport_error", started_ns=started, raw_response=raw_json if raw_json is not None else raw_text, http_status=status, error=error)
        try:
            text, usage_raw, cost, cost_source, extra = self._extract(raw_json)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            return _response(status="response_schema_error", started_ns=started, raw_response=raw_json, http_status=status, error=f"{type(exc).__name__}: {exc}")
        if text is None:
            return _response(status="empty_content", started_ns=started, raw_response=raw_json, usage_raw=usage_raw, http_status=status, cost_usd=cost, cost_source=cost_source, error="no chat text in successful response", extra=extra)
        return _response(status="ok", started_ns=started, text=text, raw_response=raw_json, usage_raw=usage_raw, http_status=status, cost_usd=cost, cost_source=cost_source, extra=extra)


class VLLMProvider(HTTPProviderBase):
    """OpenAI-compatible vLLM /chat/completions interface; creates no resources."""

    interface_name = "vllm"

    def __init__(self, model_id: str, *, base_url: str, api_key_env: str = "VLLM_API_KEY", timeout_s: float = 240.0, transport=None) -> None:
        super().__init__(model_id, api_key_env=api_key_env, timeout_s=timeout_s, transport=transport)
        self.base_url = base_url.rstrip("/")

    def _url(self) -> str:
        return self.base_url + "/chat/completions"

    def _body(self, prompt: str, seed: int, max_tokens: int, temperature: float) -> dict[str, Any]:
        return {
            "model": self.model_id,
            "messages": [{"role": "user", "content": prompt}],
            "seed": seed,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }

    def _extract(self, response: Any) -> tuple[str | None, Any, float | None, str | None, dict[str, Any]]:
        text = response["choices"][0]["message"]["content"]
        if not isinstance(text, str):
            raise TypeError("message.content must be a string")
        cost = response.get("cost") if isinstance(response, dict) else None
        return text, response.get("usage"), cost, "vllm_response" if cost is not None else None, {"finish_reason": response["choices"][0].get("finish_reason")}


class PublicEndpointProvider(HTTPProviderBase):
    """Runpod-compatible synchronous public endpoint interface; creates no resources."""

    interface_name = "public_endpoint"

    def __init__(self, model_id: str, *, endpoint_id: str | None = None, endpoint_url: str | None = None, api_key_env: str = "RUNPOD_API_KEY", timeout_s: float = 240.0, transport=None) -> None:
        super().__init__(model_id, api_key_env=api_key_env, timeout_s=timeout_s, transport=transport)
        if bool(endpoint_id) == bool(endpoint_url):
            raise ValueError("Provide exactly one of endpoint_id or endpoint_url")
        self.endpoint_id = endpoint_id
        self.endpoint_url = endpoint_url

    def _url(self) -> str:
        return self.endpoint_url or f"https://api.runpod.ai/v2/{self.endpoint_id}/runsync"

    def _body(self, prompt: str, seed: int, max_tokens: int, temperature: float) -> dict[str, Any]:
        return {
            "input": {
                "model": self.model_id,
                "messages": [{"role": "user", "content": prompt}],
                "seed": seed,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
        }

    def _extract(self, response: Any) -> tuple[str | None, Any, float | None, str | None, dict[str, Any]]:
        output = response.get("output")
        item = output[0] if isinstance(output, list) and output else output
        if not isinstance(item, dict):
            raise TypeError("public endpoint output must contain an object")
        chat = item.get("result", item)
        if not isinstance(chat, dict):
            raise TypeError("public endpoint result must be an object")
        text = chat["choices"][0]["message"]["content"]
        if not isinstance(text, str):
            raise TypeError("message.content must be a string")
        cost = item.get("cost", response.get("cost"))
        extra = {
            "job_id": response.get("id"),
            "endpoint_status": response.get("status"),
            "endpoint_delay_ms": response.get("delayTime"),
            "endpoint_execution_ms": response.get("executionTime"),
            "worker_id": response.get("workerId"),
            "finish_reason": chat["choices"][0].get("finish_reason"),
        }
        return text, chat.get("usage"), cost, "endpoint_reported" if cost is not None else None, extra


def assert_real_execution_allowed(provider: str, cli_gate: bool) -> None:
    if provider == "fake":
        return
    if not cli_gate or os.environ.get(REAL_OPT_IN) != "I_AUTHORIZE_REAL_LLM_CALLS":
        raise PermissionError(
            f"Real provider {provider!r} is disabled. It requires --allow-real-model and {REAL_OPT_IN}=I_AUTHORIZE_REAL_LLM_CALLS; no resource creation is permitted."
        )
