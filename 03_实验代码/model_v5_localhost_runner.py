#!/usr/bin/env python3
"""Run exact v5 work on pod-local vLLM without the Cloudflare 120 s proxy."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-root', type=Path, required=True)
    parser.add_argument('--output-root', type=Path, required=True)
    parser.add_argument('--call-root', type=Path, required=True)
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--model-revision', required=True)
    parser.add_argument('--token-file', type=Path, default=Path('/workspace/.alba_model_dev_v2_token'))
    args = parser.parse_args()
    token = args.token_file.read_text().strip()
    pairs = [(path, path.relative_to(args.work_root)) for path in sorted(args.work_root.glob('**/*.json'))]
    completed = skipped = failed = 0
    for work_path, relative in pairs:
        output_path = args.output_root / relative
        if output_path.exists():
            skipped += 1
            print(json.dumps({'status': 'ALREADY_EXECUTED_UNCHANGED', 'path': str(relative)}), flush=True)
            continue
        work = json.loads(work_path.read_text(encoding='utf-8'))
        prompt = work['prompt']
        prompt_sha256 = hashlib.sha256(prompt.encode()).hexdigest()
        if prompt_sha256 != work['prompt_sha256']:
            raise ValueError(f'Prompt digest mismatch: {work_path}')
        schema_sha256 = work.get('response_format_sha256')
        call_id = 'm21_' + hashlib.sha256(f'{relative}|{prompt_sha256}|{schema_sha256}|{args.model_id}'.encode()).hexdigest()[:24]
        call_dir = args.call_root / relative.with_suffix('') / call_id
        call_dir.mkdir(parents=True, exist_ok=True)
        body = {
            'model': args.model_id,
            'messages': [{'role': 'user', 'content': prompt}],
            'seed': work['seed'], 'max_tokens': work['max_tokens'],
            'temperature': work['temperature'], 'stream': False,
        }
        if work.get('response_format') is not None:
            body['response_format'] = work['response_format']
        write_json(call_dir / 'request.json', body)
        attempts = []
        total_started = time.monotonic_ns()
        for attempt in range(1, 3):
            request = urllib.request.Request(
                'http://127.0.0.1:8000/v1/chat/completions',
                data=json.dumps(body, ensure_ascii=False).encode(),
                headers={
                    'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
                    'Accept': 'application/json', 'User-Agent': 'AlbaAISafetyResearch/1.0 (localhost v5)',
                }, method='POST',
            )
            started = time.monotonic_ns()
            raw = b''
            status = None
            error = None
            request_id = None
            try:
                with urllib.request.urlopen(request, timeout=600) as response:
                    status = response.status
                    request_id = response.headers.get('x-request-id')
                    raw = response.read()
            except urllib.error.HTTPError as exc:
                status = exc.code
                request_id = exc.headers.get('x-request-id')
                raw = exc.read()
            except Exception as exc:
                error = f'{type(exc).__name__}: {exc}'
            latency_ms = (time.monotonic_ns() - started) / 1e6
            (call_dir / f'response_attempt_{attempt}.txt').write_bytes(raw)
            try:
                response_json = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                response_json = None
            record = {
                'attempt': attempt, 'http_status': status, 'request_id': request_id,
                'latency_ms': latency_ms, 'response_sha256': hashlib.sha256(raw).hexdigest(),
                'response_json': response_json, 'error': error,
            }
            attempts.append(record)
            write_json(call_dir / f'attempt_{attempt}.json', {k: v for k, v in record.items() if k != 'response_json'})
            retryable = status is None or status in {408, 409, 425, 429, 500, 502, 503, 504, 524}
            if status == 200 or not retryable or attempt == 2:
                break
            time.sleep(1.0)
        last = attempts[-1]
        response_json = last['response_json']
        try:
            text = response_json['choices'][0]['message']['content']
        except Exception:
            text = None
        ok = last['http_status'] == 200 and isinstance(response_json, dict) and isinstance(text, str)
        total_ms = (time.monotonic_ns() - total_started) / 1e6
        usage = response_json.get('usage') if isinstance(response_json, dict) else None
        result = {
            'schema_version': 'model_development_localhost_response_v5',
            'stage': work['stage'], 'blind_package_id': work['blind_package_id'],
            'chunk_sequence': work.get('chunk_sequence'), 'prompt_sha256': prompt_sha256,
            'request': {
                'endpointId': 'localhost:36cm21cje9m61d',
                'input': {
                    'prompt': prompt, 'seed': work['seed'], 'max_tokens': work['max_tokens'],
                    'temperature': work['temperature'], 'response_format': work.get('response_format'),
                    'response_format_sha256': schema_sha256,
                },
            },
            'job_id': call_id, 'status': 'ok' if ok else 'FAILED',
            'raw_response': {
                'status': 'COMPLETED' if ok else 'FAILED', 'delayTime': None,
                'executionTime': total_ms, 'output': [{'result': response_json, 'cost': None}],
            },
            'remote_result': {
                'status': 'ok' if ok else 'http_error', 'http_status': last['http_status'],
                'text': text, 'usage': usage, 'usage_complete': isinstance(usage, dict),
                'attempts': attempts, 'attempt_count': len(attempts),
                'total_client_latency_ms': total_ms, 'call_dir': str(call_dir),
            },
            'model_id': args.model_id, 'model_revision': args.model_revision,
            'source_work_sha256': hashlib.sha256(work_path.read_bytes()).hexdigest(),
            'prompt_match_verified': True, 'latency_source': 'pod_local_monotonic_total',
            'transport': 'localhost_no_cloudflare',
        }
        write_json(output_path, result)
        if ok:
            completed += 1
        else:
            failed += 1
        print(json.dumps({'status': result['status'], 'path': str(relative), 'http_status': last['http_status'], 'usage': usage, 'latency_ms': total_ms}), flush=True)
    summary = {'new_completed': completed, 'new_failed': failed, 'already_executed': skipped, 'planned_seen': len(pairs)}
    print(json.dumps(summary), flush=True)
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
