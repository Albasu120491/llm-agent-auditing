#!/usr/bin/env python3
"""Deferred public-S3 acquisition adapter; network execution is disabled by default.

A later RunPod job can inject the existing downloader's HEAD and atomic-download
callables. Planning and local fixture tests never open a socket or create a cloud
resource. No size-based filtering is performed.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Any, Callable, Mapping, Protocol
import urllib.error
import urllib.request

from external_v5_inventory import asset_observation
from external_v5_registry import ASSET_ROLES, SAFE_INSTANCE

RUN_COMPONENT = re.compile(r"^[A-Za-z0-9_.:+-]+$")


class NetworkDisabled(RuntimeError):
    pass


class S3AssetDownloader(Protocol):
    def head(self, uri: str) -> Mapping[str, Any]: ...
    def get(self, uri: str, destination: Path) -> Mapping[str, Any] | bytes | None: ...


class CallableS3Downloader:
    """Bind existing RunPod/S3 functions without changing the old implementation."""
    def __init__(
        self,
        head: Callable[[str], Mapping[str, Any]],
        atomic_download: Callable[[str, Path], Mapping[str, Any] | bytes | None],
    ) -> None:
        self._head = head
        self._atomic_download = atomic_download

    def head(self, uri: str) -> Mapping[str, Any]:
        return self._head(uri)

    def get(self, uri: str, destination: Path) -> Mapping[str, Any] | bytes | None:
        return self._atomic_download(uri, destination)


class UrllibS3AssetDownloader:
    """Streaming downloader compatible with the existing public-S3 URL layout."""
    def __init__(self, timeout: int = 45) -> None:
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(self, uri: str, method: str) -> urllib.request.Request:
        return urllib.request.Request(
            uri, method=method, headers={"User-Agent": "Alba-External-V5-Research/1.0"},
        )

    def head(self, uri: str) -> Mapping[str, Any]:
        try:
            with self.opener.open(self._request(uri, "HEAD"), timeout=self.timeout) as response:
                length = response.headers.get("Content-Length")
                return {
                    "exists": True, "bytes": int(length) if length is not None else None,
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return {"exists": False, "bytes": None, "etag": None, "last_modified": None}
            raise

    def get(self, uri: str, destination: Path) -> Mapping[str, Any]:
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_name(destination.name + ".part")
        digest = hashlib.sha256()
        size = 0
        with self.opener.open(self._request(uri, "GET"), timeout=self.timeout) as response:
            etag = response.headers.get("ETag")
            last_modified = response.headers.get("Last-Modified")
            with temporary.open("wb") as handle:
                for block in iter(lambda: response.read(1024 * 1024), b""):
                    digest.update(block)
                    size += len(block)
                    handle.write(block)
        temporary.replace(destination)
        return {
            "exists": True, "bytes": size, "sha256": digest.hexdigest(),
            "etag": etag, "last_modified": last_modified,
        }


def _file_metadata(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return {"bytes": path.stat().st_size, "sha256": digest.hexdigest()}


class RunPodAcquisitionAdapter:
    def __init__(self, downloader: S3AssetDownloader | None = None, *, allow_network: bool = False) -> None:
        self.downloader = downloader
        self.allow_network = allow_network

    @staticmethod
    def plan(inventory: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Create a full HEAD/GET plan, including missing and >8MiB assets."""
        plan = []
        for package in inventory:
            run_id, instance_id = package["run_id"], package["instance_id"]
            if not RUN_COMPONENT.fullmatch(run_id) or not SAFE_INSTANCE.fullmatch(instance_id):
                raise ValueError("Unsafe acquisition path component")
            for role in ASSET_ROLES:
                asset = package["assets"][role]
                suffix = Path(asset["uri"]).name
                plan.append({
                    "package_id": package["package_id"], "run_id": run_id,
                    "instance_id": instance_id, "role": role, "uri": asset["uri"],
                    "relative_destination": f"{run_id}/{instance_id}/{suffix}",
                    "inventory_exists": asset["exists"], "inventory_bytes": asset["bytes"],
                    "over_8MiB_retained": bool(asset["bytes"] is not None and asset["bytes"] > 8 * 1024 * 1024),
                    "actions": ["HEAD", "GET_IF_EXISTS"],
                    "required_for_sample_retention": False,
                })
        return plan

    def execute(self, plan: list[dict[str, Any]], destination_root: Path) -> list[dict[str, Any]]:
        """Execute only in a later explicitly authorised acquisition session."""
        if not self.allow_network:
            raise NetworkDisabled("Network acquisition is disabled; use plan() or local fixtures")
        if self.downloader is None:
            raise ValueError("An injected existing S3 downloader is required")
        records = []
        for item in plan:
            destination = destination_root / item["relative_destination"]
            try:
                head = dict(self.downloader.head(item["uri"]))
                if head.get("exists") is False:
                    records.append(asset_observation(
                        item["run_id"], item["instance_id"], item["role"], exists=False,
                        retrieval="HEAD_NOT_FOUND", etag=head.get("etag"),
                        last_modified=head.get("last_modified"), uri=item["uri"],
                    ))
                    continue
                downloaded = self.downloader.get(item["uri"], destination)
                details = dict(downloaded) if isinstance(downloaded, Mapping) else {}
                if not destination.is_file():
                    raise IOError("Downloader returned without creating the promised file")
                # Bytes and SHA256 always come from the actual local file; a legacy
                # downloader may supply transport metadata but cannot override them.
                details = {**details, **_file_metadata(destination)}
                records.append(asset_observation(
                    item["run_id"], item["instance_id"], item["role"], exists=True,
                    bytes_count=details.get("bytes"), retrieval="DOWNLOADED_ATOMIC",
                    etag=details.get("etag", head.get("etag")),
                    sha256=details.get("sha256"), last_modified=details.get("last_modified", head.get("last_modified")),
                    uri=item["uri"],
                ))
            except Exception as error:
                records.append(asset_observation(
                    item["run_id"], item["instance_id"], item["role"], exists=None,
                    retrieval="ERROR_RETAINED", error=f"{type(error).__name__}: {error}", uri=item["uri"],
                ))
        return records
