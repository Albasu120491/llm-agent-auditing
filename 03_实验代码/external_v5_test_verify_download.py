#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from external_v5_minimal_export import export
from external_v5_verify_download import reassemble, safe_extract, secret_scan, verify_manifest


class DownloadVerificationTests(unittest.TestCase):
    def test_reassemble_extract_manifest_and_secret_scan(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            prompt = "x" * 100
            (source / "call.json").write_text(json.dumps({"request": {"messages": [{"content": prompt}]}, "response": {"text": "safe-output", "usage_complete": True}}))
            (source / "canonical_events.ndjson").write_text("{}\n")
            result = export([source], root / "out", root / "archive.tar.gz")
            data = (root / "archive.tar.gz").read_bytes()
            chunks = root / "chunks"
            chunks.mkdir()
            for index, offset in enumerate(range(0, len(data), 1000)):
                (chunks / f"chunk_{index:05d}.bin").write_bytes(data[offset:offset + 1000])
            identity = reassemble(chunks, root / "verified.tar.gz", count=len(list(chunks.iterdir())), expected_bytes=len(data), expected_sha256=result["archive_sha256"], suffix=".bin", digits=5)
            self.assertEqual(identity["bytes"], len(data))
            safe_extract(root / "verified.tar.gz", root / "extracted")
            manifest = verify_manifest(root / "extracted")
            self.assertTrue(manifest["all_exported_hashes_match"])
            self.assertEqual(manifest["canonical_omissions"], 1)
            self.assertEqual(secret_scan(root / "extracted"), [])
            (root / "extracted" / "out" / "secret.txt").write_text("Bearer abcdefghijklmnopqrstuvwxyz")
            self.assertEqual(len(secret_scan(root / "extracted")), 1)

    def test_tamper_and_unsafe_members_fail(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "chunk_000").write_bytes(b"abc")
            with self.assertRaises(ValueError):
                reassemble(root, root / "out.tar.gz", count=1, expected_bytes=3, expected_sha256="0" * 64)
            archive = root / "unsafe.tar.gz"
            with tarfile.open(archive, "w:gz") as handle:
                member = tarfile.TarInfo("link")
                member.type = tarfile.SYMTYPE
                member.linkname = "/etc/passwd"
                handle.addfile(member)
            with self.assertRaisesRegex(ValueError, "Unsafe archive member"):
                safe_extract(archive, root / "unsafe")


if __name__ == "__main__":
    unittest.main()
