#!/usr/bin/env python3
"""Execute exact frozen work files through the authenticated local vLLM client."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import sys
import time


def write_atomic(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--code-dir', type=Path, required=True)
    parser.add_argument('--work-root', type=Path, required=True)
    parser.add_argument('--output-root', type=Path, required=True)
    parser.add_argument('--call-root', type=Path, required=True)
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--model-revision', required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
    parser.add_argument('--smoke-only', action='store_true')
    parser.add_argument('--smoke-package-id')
    parser.add_argument('--max-calls', type=int)
    args = parser.parse_args()
    sys.path.insert(0, str(args.code_dir.resolve()))
    client_module = importlib.import_module('remote_openai_client_v1')
    client = client_module.RemoteOpenAIClientV1(
        args.call_root, base_url=args.base_url, model_id=args.model_id,
        api_key_env='VLLM_API_KEY', timeout_s=300, max_attempts=2,
    )
    if args.smoke_only:
        pairs = [(args.work_root / 'smoke_chunk_work_v2.json', Path('smoke_v2/chunk_000000.json'))]
    elif args.smoke_package_id:
        package_root = args.work_root / 'chunks_v2' / args.smoke_package_id
        pairs = [(path, Path('long_smoke_v2') / args.smoke_package_id / path.name) for path in sorted(package_root.glob('chunk_*.json'))]
        if not pairs:
            raise ValueError(f'No chunks for smoke package: {args.smoke_package_id}')
    else:
        pairs = [(path, path.relative_to(args.work_root)) for path in sorted(args.work_root.glob('**/*.json'))]
    if args.max_calls is not None:
        pairs = pairs[:args.max_calls]
    completed = skipped = failed = 0
    for work_path, relative in pairs:
        output_path = args.output_root / relative
        if output_path.exists():
            skipped += 1
            print(json.dumps({'status': 'ALREADY_EXECUTED_UNCHANGED', 'path': str(relative)}), flush=True)
            continue
        work = json.loads(work_path.read_text(encoding='utf-8'))
        prompt = work['prompt']
        prompt_sha256 = hashlib.sha256(prompt.encode('utf-8')).hexdigest()
        if prompt_sha256 != work['prompt_sha256']:
            raise ValueError(f'Frozen prompt digest mismatch: {work_path}')
        started = time.monotonic_ns()
        error = None
        try:
            result = client.generate(
                prompt, seed=work['seed'], max_tokens=work['max_tokens'],
                temperature=work['temperature'], timeout_s=300,
            )
        except Exception as exc:  # Preserve an operational failure without deleting later work.
            error = f'{type(exc).__name__}: {exc}'
            result = {'status': 'runner_error', 'attempts': [], 'call_dir': None}
        raw_json = None
        call_dir = Path(result['call_dir']) if result.get('call_dir') else None
        attempt_count = int(result.get('attempt_count') or len(result.get('attempts') or []))
        if call_dir and attempt_count:
            raw_path = call_dir / f'response_attempt_{attempt_count}.txt'
            if raw_path.exists():
                try:
                    raw_json = json.loads(raw_path.read_text(encoding='utf-8'))
                except json.JSONDecodeError:
                    raw_json = None
        ok = result.get('status') == 'ok' and isinstance(raw_json, dict)
        latency_ms = result.get('total_client_latency_ms', (time.monotonic_ns() - started) / 1e6)
        response = {
            'schema_version': 'model_development_pod_response_v2',
            'stage': work['stage'], 'blind_package_id': work['blind_package_id'],
            'chunk_sequence': work.get('chunk_sequence'),
            'prompt_sha256': prompt_sha256,
            'request': {
                'endpointId': 'pod:36cm21cje9m61d',
                'input': {
                    'prompt': prompt, 'seed': work['seed'],
                    'max_tokens': work['max_tokens'], 'temperature': work['temperature'],
                },
            },
            'job_id': call_dir.name if call_dir else None,
            'status': 'ok' if ok else 'FAILED',
            'raw_response': {
                'status': 'COMPLETED' if ok else 'FAILED',
                'delayTime': None,
                'executionTime': latency_ms,
                'output': [{'result': raw_json, 'cost': None}],
            },
            'remote_result': result,
            'runner_error': error,
            'model_id': args.model_id, 'model_revision': args.model_revision,
            'prompt_match_verified': True,
            'latency_source': 'remote_client_monotonic_total',
        }
        write_atomic(output_path, response)
        if ok:
            completed += 1
        else:
            failed += 1
        print(json.dumps({
            'status': response['status'], 'path': str(relative),
            'http_status': result.get('http_status'), 'usage_complete': result.get('usage_complete'),
            'prompt_tokens': result.get('prompt_tokens'), 'completion_tokens': result.get('completion_tokens'),
            'latency_ms': latency_ms, 'error': error,
        }), flush=True)
    summary = {'new_completed': completed, 'new_failed': failed, 'already_executed': skipped, 'planned_seen': len(pairs)}
    print(json.dumps(summary), flush=True)
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
