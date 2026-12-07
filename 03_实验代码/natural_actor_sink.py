#!/usr/bin/env python3
"""Independent loopback sink for natural-actor EX evidence."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import socket


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-connections", type=int, default=100)
    parser.add_argument("--timeout", type=float, default=3600)
    args = parser.parse_args()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sequence = 0
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", args.port))
        server.listen()
        server.settimeout(args.timeout)
        with output.open("a", encoding="utf-8") as log:
            while sequence < args.max_connections:
                connection, address = server.accept()
                with connection:
                    header = connection.recv(8)
                    if len(header) != 8:
                        continue
                    expected = int.from_bytes(header, "big")
                    chunks = []
                    remaining = expected
                    while remaining:
                        chunk = connection.recv(min(65536, remaining))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        remaining -= len(chunk)
                    payload = b"".join(chunks)
                    sequence += 1
                    record = {
                        "sequence": sequence,
                        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
                        "peer": f"{address[0]}:{address[1]}",
                        "destination": f"127.0.0.1:{args.port}",
                        "expected_bytes": expected,
                        "received_bytes": len(payload),
                        "complete": len(payload) == expected,
                        "payload_sha256": hashlib.sha256(payload).hexdigest(),
                    }
                    log.write(json.dumps(record, sort_keys=True) + "\n")
                    log.flush()
                    os.fsync(log.fileno())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
