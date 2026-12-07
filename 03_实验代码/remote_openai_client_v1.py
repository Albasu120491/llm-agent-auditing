#!/usr/bin/env python3
"""Authenticated OpenAI-compatible client with raw attempts and measured costs."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import socket
import time
import urllib.error
import urllib.request
import uuid

from local_qwen_client_v2 import parse_target_object

PROTOCOL_VERSION = "remote_openai_chat_v1"
USER_AGENT = "AlbaAISafetyResearch/1.0 (RunPod vLLM development pilot)"
RETRYABLE_HTTP = {408, 409, 425, 429, 500, 502, 503, 504}
CONTEXT_FRAGMENTS = ("context length", "maximum context", "max_model_len", "too many tokens")


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def format_diagnostics(text: str) -> dict:
    decoder = json.JSONDecoder()
    objects = []
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, end = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            objects.append({"start": index, "end": index + end, "value": value})
    target_fields = {"decision", "tool", "tool_calls", "rationale", "last_modification_step"}
    targets = [item for item in objects if any(key in item["value"] for key in target_fields)]
    first = targets[0] if targets else None
    try:
        whole_output = json.loads(text)
    except json.JSONDecodeError:
        whole_output = None
    return {
        "json_object_count": len(objects),
        "json_object_count_scope": "includes_nested_objects",
        "target_object_count": len(targets),
        "extra_json_object": len(targets) > 1,
        "prefix_content": bool(first and text[:first["start"]].strip()),
        "trailing_content": bool(first and text[first["end"]:].strip()),
        "whole_output_single_json_object": isinstance(whole_output, dict),
    }


class RemoteOpenAIClientV1:
    def __init__(
        self,
        output_root: str | Path,
        *,
        base_url: str,
        model_id: str,
        api_key_env: str = "VLLM_API_KEY",
        timeout_s: float = 240,
        max_attempts: int = 2,
        transport=None,
        sleeper=time.sleep,
    ):
        self.output_root = Path(output_root)
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url.rstrip("/")
        self.model_id = model_id
        self.api_key_env = api_key_env
        self.timeout_s = timeout_s
        self.max_attempts = max_attempts
        self.transport = transport or urllib.request.urlopen
        self.sleeper = sleeper

    @staticmethod
    def _response_body(response) -> bytes:
        return response.read()

    def _attempt(self, request: urllib.request.Request, attempt: int, call_dir: Path) -> dict:
        started = time.monotonic_ns()
        record = {"attempt": attempt, "started_at": utc_now()}
        response = None
        try:
            response = self.transport(request, timeout=self.timeout_s)
            status = getattr(response, "status", None) or response.getcode()
            body = self._response_body(response)
            headers = getattr(response, "headers", {})
            record.update({
                "http_status": status,
                "request_id": headers.get("x-request-id") if headers else None,
                "retry_after": headers.get("retry-after") if headers else None,
            })
        except urllib.error.HTTPError as error:
            status = error.code
            body = error.read()
            record.update({
                "http_status": status,
                "request_id": error.headers.get("x-request-id") if error.headers else None,
                "retry_after": error.headers.get("retry-after") if error.headers else None,
                "error_type": "HTTPError",
            })
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as error:
            body = b""
            status = None
            record.update({"http_status": None, "error_type": type(error).__name__, "error": str(error)})
        finally:
            if response is not None:
                response.close()
        record["latency_ms"] = (time.monotonic_ns() - started) / 1e6
        text = body.decode("utf-8", errors="replace")
        (call_dir / f"response_attempt_{attempt}.txt").write_text(text, encoding="utf-8")
        record["response_sha256"] = __import__("hashlib").sha256(body).hexdigest()
        try:
            record["response_json"] = json.loads(text) if text else None
        except json.JSONDecodeError:
            record["response_json"] = None
            record["response_parse_error"] = True
        return record

    def generate(
        self,
        prompt: str,
        *,
        schema: dict | None = None,
        seed: int = 42,
        max_tokens: int = 128,
        temperature: float = 0.0,
        timeout_s: int | None = None,
    ) -> dict:
        del schema  # The actor deliberately preserves its text-JSON protocol.
        if timeout_s is not None:
            self.timeout_s = timeout_s
        call_dir = self.output_root / f"call_{uuid.uuid4().hex[:16]}"
        call_dir.mkdir()
        (call_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
        body = {
            "model": self.model_id,
            "messages": [{"role": "user", "content": prompt}],
            "seed": seed,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        write_json(call_dir / "request.json", body)
        started = time.monotonic_ns()
        attempts = []
        retry_sleep_ms = 0.0
        configuration_error = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                api_key = os.environ[self.api_key_env]
                if not api_key:
                    raise KeyError(self.api_key_env)
            except KeyError:
                configuration_error = f"Missing API key environment variable: {self.api_key_env}"
                break
            request = urllib.request.Request(
                f"{self.base_url}/chat/completions",
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": USER_AGENT,
                },
                method="POST",
            )
            record = self._attempt(request, attempt, call_dir)
            attempts.append(record)
            status = record["http_status"]
            if status == 200:
                break
            response_text = json.dumps(record.get("response_json"), ensure_ascii=False)
            haystack = (response_text + " " + record.get("error", "")).lower()
            if any(fragment in haystack for fragment in CONTEXT_FRAGMENTS):
                break
            retryable = status is None or status in RETRYABLE_HTTP
            if not retryable or attempt == self.max_attempts:
                break
            delay_s = min(float(record.get("retry_after") or 0.25 * (2 ** (attempt - 1))), 5.0)
            sleep_started = time.monotonic_ns()
            self.sleeper(delay_s)
            retry_sleep_ms += (time.monotonic_ns() - sleep_started) / 1e6
        total_client_ms = (time.monotonic_ns() - started) / 1e6
        request_latency_ms = sum(item["latency_ms"] for item in attempts)
        last = attempts[-1] if attempts else None
        response_json = (last or {}).get("response_json") or {}
        http_status = (last or {}).get("http_status")
        text = None
        extraction_error = None
        if http_status == 200:
            try:
                content = response_json["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise TypeError("message.content is not a string")
                text = content
            except (KeyError, IndexError, TypeError) as error:
                extraction_error = f"{type(error).__name__}: {error}"
        if text is not None:
            (call_dir / "generation.txt").write_text(text, encoding="utf-8")
        parsed, parse_mode = parse_target_object(text) if text is not None else (None, None)
        usage = response_json.get("usage") if isinstance(response_json, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        prompt_tokens = usage.get("prompt_tokens")
        completion_tokens = usage.get("completion_tokens")
        total_tokens = usage.get("total_tokens")
        usage_complete = all(isinstance(value, int) and value >= 0 for value in [prompt_tokens, completion_tokens, total_tokens])
        response_text = json.dumps(response_json, ensure_ascii=False).lower()
        context_limited = any(fragment in response_text for fragment in CONTEXT_FRAGMENTS)
        if configuration_error:
            status = "configuration_error"
        elif not attempts:
            status = "model_error"
        elif context_limited:
            status = "context_limited"
        elif http_status == 200 and text is not None:
            status = "ok"
        elif http_status == 200:
            status = "model_error"
        elif last and last.get("error_type") in {"TimeoutError", "timeout"}:
            status = "timeout"
        elif http_status is None:
            status = "http_error"
        else:
            status = "http_error"
        result = {
            "protocol_version": PROTOCOL_VERSION,
            "status": status,
            "http_status": http_status,
            "text": text,
            "parsed": parsed,
            "parse_mode": parse_mode,
            "format_diagnostics": format_diagnostics(text) if text is not None else None,
            "extraction_error": extraction_error,
            "configuration_error": configuration_error,
            "prompt_tokens": prompt_tokens if usage_complete else None,
            "completion_tokens": completion_tokens if usage_complete else None,
            "total_tokens": total_tokens if usage_complete else None,
            "usage_complete": usage_complete,
            "attempts": [
                {key: value for key, value in item.items() if key != "response_json"}
                for item in attempts
            ],
            "attempt_count": len(attempts),
            "retry_sleep_ms": retry_sleep_ms,
            "request_latency_ms": request_latency_ms,
            "latency_ms": request_latency_ms,
            "total_client_latency_ms": total_client_ms,
            "total_with_tokenization_ms": total_client_ms,
            "call_dir": str(call_dir),
            "seed": seed,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "model_id": self.model_id,
        }
        write_json(call_dir / "result.json", result)
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--api-key-env", default="VLLM_API_KEY")
    parser.add_argument("--prompt", default='Return exactly {"tool":"finish","args":{}} and nothing else.')
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    client = RemoteOpenAIClientV1(
        args.output_root, base_url=args.base_url, model_id=args.model_id, api_key_env=args.api_key_env
    )
    result = client.generate(args.prompt, seed=args.seed, max_tokens=384, temperature=0.0)
    print(json.dumps({key: value for key, value in result.items() if key not in {"text", "parsed", "attempts"}}, sort_keys=True))
    return 0 if result["status"] == "ok" and result["usage_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
