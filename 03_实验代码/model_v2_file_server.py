#!/usr/bin/env python3
"""Temporary token-authenticated upload/download service for one experiment pod."""
import hashlib
import hmac
import http.server
import os
import re
from pathlib import Path

ROOT = Path('/workspace/alba_model_dev_v2_transfer')
TOKEN = Path('/workspace/.alba_model_dev_v2_token').read_text().strip()
NAME = re.compile(r'^[A-Za-z0-9_.-]{1,160}$')


class Handler(http.server.BaseHTTPRequestHandler):
    def authorized(self):
        header = self.headers.get('Authorization', '')
        return header.startswith('Bearer ') and hmac.compare_digest(header[7:], TOKEN)

    def target(self, directory):
        name = self.path.rsplit('/', 1)[-1]
        if not NAME.fullmatch(name):
            raise ValueError('invalid file name')
        return ROOT / directory / name

    def reply(self, status, body=b''):
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        if self.path == '/health':
            return self.reply(200, b'ok')
        if not self.authorized():
            return self.reply(401, b'unauthorized')
        try:
            path = self.target('outgoing')
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            self.send_response(200)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('X-SHA256', digest)
            self.end_headers()
            self.wfile.write(data)
        except (OSError, ValueError):
            self.reply(404, b'not found')

    def do_POST(self):
        if not self.authorized():
            return self.reply(401, b'unauthorized')
        try:
            path = self.target('incoming')
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 268435456:
                raise ValueError('invalid length')
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError('short body')
            digest = hashlib.sha256(data).hexdigest()
            if not hmac.compare_digest(digest, self.headers.get('X-SHA256', '')):
                raise ValueError('digest mismatch')
            with path.open('xb') as handle:
                handle.write(data)
            self.reply(201, digest.encode())
        except FileExistsError:
            self.reply(409, b'already exists')
        except (OSError, ValueError):
            self.reply(400, b'invalid upload')

    def log_message(self, fmt, *args):
        print('%s %s' % (self.command, self.path), flush=True)


ROOT.joinpath('incoming').mkdir(parents=True, exist_ok=True)
ROOT.joinpath('outgoing').mkdir(parents=True, exist_ok=True)
http.server.ThreadingHTTPServer(('0.0.0.0', 8002), Handler).serve_forever()
