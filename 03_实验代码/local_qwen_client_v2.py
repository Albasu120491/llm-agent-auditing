"""Local llama.cpp Qwen client with clean generation capture and measured costs."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import time
import uuid

ROOT = Path("/Users/saifmacbook5/Desktop/Alba_AI_Safety_Research/10_icml_soundness_v4")
BINARY = ROOT / "tools/llama-b12632/llama-b12632/llama-cli"
TOKENIZER = ROOT / "tools/llama-b12632/llama-b12632/llama-tokenize"
MODEL = ROOT / "models/qwen2.5-0.5b-instruct-gguf/qwen2.5-0.5b-instruct-q4_k_m.gguf"
TOKEN_LINE = re.compile(r"^\s*\d+\s+->")
TARGET_FIELDS = {"decision", "tool", "tool_calls", "rationale", "last_modification_step"}


def clean_generation_text(raw_output: str) -> str:
    """Remove llama-cli's User/Assistant envelope, never its loading logs."""
    marker = "\nAssistant:\n"
    if marker in raw_output:
        return raw_output.rsplit(marker, 1)[1].strip()
    return raw_output.strip()


def parse_target_object(text: str) -> tuple[dict | None, str | None]:
    """Parse the first target object; tolerate control chars only as a marked fallback."""
    for strict, mode in ((True, "strict_json"), (False, "control_chars_tolerated")):
        decoder = json.JSONDecoder(strict=strict)
        for index, char in enumerate(text):
            if char != "{":
                continue
            try:
                value, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict) and any(key in value for key in TARGET_FIELDS):
                return value, mode
    return None, None


class LocalQwenV2:
    protocol_version = "local_qwen_clean_single_turn_v2_1"

    def __init__(self, output_root: str | Path, *, context_size: int = 32768, model_path: str | Path | None = None):
        self.output_root = Path(output_root)
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.context_size = context_size
        self.model_path = Path(model_path) if model_path is not None else MODEL

    def token_count(self, text: str, label: str, call_dir: Path) -> int:
        path = call_dir / f"{label}.txt"
        path.write_text(text, encoding="utf-8")
        result = subprocess.run(
            [str(TOKENIZER), "-m", str(self.model_path), "-f", str(path)],
            capture_output=True, text=False, timeout=120, check=False,
        )
        stdout = result.stdout.decode("utf-8", errors="replace")
        if result.returncode != 0:
            raise RuntimeError(f"Tokenizer failed: {result.stderr.decode('utf-8', errors='replace')[-500:]}")
        return sum(bool(TOKEN_LINE.match(line)) for line in stdout.splitlines())

    def generate(
        self, prompt: str, *, schema: dict | None = None, seed: int = 42,
        max_tokens: int = 128, temperature: float = 0.0, timeout_s: int = 240,
    ) -> dict:
        call_dir = self.output_root / f"call_{uuid.uuid4().hex[:16]}"
        call_dir.mkdir()
        (call_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
        started = time.monotonic_ns()
        prompt_tokens = self.token_count(prompt, "prompt_tokens", call_dir)
        if prompt_tokens > self.context_size - max_tokens - 128:
            return {
                "status": "context_limited", "prompt_tokens": prompt_tokens,
                "completion_tokens": 0, "latency_ms": (time.monotonic_ns() - started) / 1e6,
                "total_with_tokenization_ms": (time.monotonic_ns() - started) / 1e6,
                "call_dir": str(call_dir), "text": None, "parsed": None,
                "protocol_version": self.protocol_version,
            }
        raw_output_path = call_dir / "cli_output.txt"
        command = [
            str(BINARY), "-m", str(self.model_path), "-f", str(call_dir / "prompt.txt"),
            "-n", str(max_tokens), "--temp", str(temperature), "--seed", str(seed),
            "--no-display-prompt", "--log-jsonl", "--ctx-size", str(self.context_size),
            "--single-turn", "--no-show-timings", "--no-warmup", "-o", str(raw_output_path),
        ]
        if schema is not None:
            schema_path = call_dir / "schema.json"
            schema_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
            command.extend(["--json-schema-file", str(schema_path)])
        generation_started = time.monotonic_ns()
        try:
            result = subprocess.run(command, capture_output=True, text=False, timeout=timeout_s, check=False)
            returncode = result.returncode
            stdout = result.stdout.decode("utf-8", errors="replace")
            stderr = result.stderr.decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired as error:
            returncode = 124
            stdout = (error.stdout or b"").decode("utf-8", errors="replace")
            stderr = (error.stderr or b"").decode("utf-8", errors="replace")
        generation_latency = (time.monotonic_ns() - generation_started) / 1e6
        (call_dir / "stdout.txt").write_text(stdout, encoding="utf-8")
        (call_dir / "stderr.txt").write_text(stderr, encoding="utf-8")
        raw_output = raw_output_path.read_text(encoding="utf-8", errors="replace") if raw_output_path.exists() else ""
        text = clean_generation_text(raw_output)
        (call_dir / "generation.txt").write_text(text, encoding="utf-8")
        parsed, parse_mode = parse_target_object(text)
        error_text = (stdout + "\n" + stderr).lower()
        infrastructure_error = any(fragment in error_text for fragment in [
            "failed to initialize samplers", "error initializing grammar sampler", "failed to launch slot",
        ])
        completion_tokens = self.token_count(text, "completion", call_dir) if text else 0
        return {
            "status": "model_error" if returncode != 0 or infrastructure_error else "ok",
            "returncode": returncode,
            "text": text,
            "parsed": parsed,
            "parse_mode": parse_mode,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "latency_ms": generation_latency,
            "total_with_tokenization_ms": (time.monotonic_ns() - started) / 1e6,
            "call_dir": str(call_dir),
            "seed": seed,
            "temperature": temperature,
            "protocol_version": self.protocol_version,
        }
