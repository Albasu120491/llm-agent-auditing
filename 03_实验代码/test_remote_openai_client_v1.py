#!/usr/bin/env python3
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from remote_openai_client_v1 import RemoteOpenAIClientV1


class FakeResponse:
    def __init__(self, value, status=200, headers=None):
        self.body = value.encode() if isinstance(value, str) else value
        self.status = status
        self.headers = headers or {}
        self.stream = io.BytesIO(self.body)

    def read(self):
        return self.stream.read()

    def getcode(self):
        return self.status

    def close(self):
        pass


class FakeTransport:
    def __init__(self, items):
        self.items = list(items)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def completion(text='{"tool":"finish","args":{}}', usage=True):
    value = {"choices": [{"message": {"role": "assistant", "content": text}}]}
    if usage:
        value["usage"] = {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
    return json.dumps(value)


def http_error(status, value):
    return urllib.error.HTTPError("http://test", status, "error", {"retry-after": "0"}, io.BytesIO(value.encode()))


class RemoteClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {"TEST_VLLM_KEY": "super-secret-test-key"}, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def client(self, transport, attempts=2):
        return RemoteOpenAIClientV1(
            self.root,
            base_url="http://test/v1",
            model_id="Qwen/Qwen2.5-32B-Instruct",
            api_key_env="TEST_VLLM_KEY",
            transport=transport,
            sleeper=lambda _: None,
            max_attempts=attempts,
        )

    def test_usage_request_and_format_diagnostics(self):
        transport = FakeTransport([FakeResponse(completion('prefix {"tool":"finish","args":{}} suffix'))])
        result = self.client(transport).generate("public prompt", seed=11, max_tokens=384, temperature=0.0)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["prompt_tokens"], 11)
        self.assertEqual(result["parsed"]["tool"], "finish")
        self.assertTrue(result["format_diagnostics"]["prefix_content"])
        self.assertTrue(result["format_diagnostics"]["trailing_content"])
        body = json.loads(transport.requests[0][0].data)
        self.assertEqual(body["seed"], 11)
        self.assertEqual(body["max_tokens"], 384)
        self.assertEqual(body["temperature"], 0.0)
        self.assertTrue(transport.requests[0][0].get_header("User-agent").startswith("AlbaAISafetyResearch/"))
        for path in self.root.rglob("*"): 
            if path.is_file():
                self.assertNotIn("super-secret-test-key", path.read_text())

    def test_missing_usage_is_null_not_zero(self):
        transport = FakeTransport([FakeResponse(completion(usage=False))])
        result = self.client(transport).generate("prompt")
        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["usage_complete"])
        self.assertTrue(result["format_diagnostics"]["whole_output_single_json_object"])
        self.assertIsNone(result["prompt_tokens"])
        self.assertIsNone(result["completion_tokens"])

    def test_retry_preserves_each_attempt(self):
        transport = FakeTransport([
            http_error(429, '{"error":"rate limited"}'),
            FakeResponse(completion()),
        ])
        result = self.client(transport).generate("prompt")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["attempt_count"], 2)
        self.assertEqual(result["attempts"][0]["http_status"], 429)
        self.assertEqual(result["attempts"][1]["http_status"], 200)
        self.assertEqual(result["request_latency_ms"], sum(item["latency_ms"] for item in result["attempts"]))
        self.assertTrue((self.root / list(self.root.glob("call_*"))[0].name / "response_attempt_1.txt").exists())

    def test_context_error_is_not_retried(self):
        transport = FakeTransport([http_error(400, '{"error":"maximum context length exceeded"}')])
        result = self.client(transport).generate("prompt")
        self.assertEqual(result["status"], "context_limited")
        self.assertEqual(result["attempt_count"], 1)
        self.assertIsNone(result["prompt_tokens"])

    def test_timeout_can_retry_and_malformed_response_is_model_error(self):
        transport = FakeTransport([TimeoutError("timeout"), FakeResponse(completion())])
        result = self.client(transport).generate("prompt")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["attempt_count"], 2)
        malformed = self.client(FakeTransport([FakeResponse("not-json")])).generate("prompt")
        self.assertEqual(malformed["status"], "model_error")
        self.assertIsNotNone(malformed["extraction_error"])

    def test_missing_key_is_configuration_error_without_network(self):
        transport = FakeTransport([])
        with patch.dict(os.environ, {}, clear=True):
            result = self.client(transport).generate("prompt")
        self.assertEqual(result["status"], "configuration_error")
        self.assertEqual(transport.requests, [])


if __name__ == "__main__":
    unittest.main()
