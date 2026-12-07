#!/usr/bin/env python3
"""OpenAI-compatible vLLM provider with per-call guided JSON schemas."""
from __future__ import annotations

from typing import Any, Mapping

from llm_proof_v5_providers import VLLMProvider


class GuidedVLLMProvider(VLLMProvider):
    """Reuse the frozen one-attempt HTTP provider without modifying its implementation."""

    interface_name = "guided_vllm"

    def generate(
        self,
        prompt: str,
        *,
        seed: int,
        max_tokens: int,
        temperature: float = 0.0,
        call_id: str,
        schema: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._guided_schema = schema
        return super().generate(
            prompt,
            seed=seed,
            max_tokens=max_tokens,
            temperature=temperature,
            call_id=call_id,
        )

    def _body(self, prompt: str, seed: int, max_tokens: int, temperature: float) -> dict[str, Any]:
        body = super()._body(prompt, seed, max_tokens, temperature)
        schema = getattr(self, "_guided_schema", None)
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema["name"],
                    "strict": True,
                    "schema": schema["schema"],
                },
            }
        return body
