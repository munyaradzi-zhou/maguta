"""Content addressed storage for raw source payloads.

Every byte that enters Maguta is stored exactly as downloaded, named by its sha256, with a
manifest recording where and when it came from. Analytics read only from snapshots, never
from the network, so any figure can be recomputed later from the same bytes.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

SNAPSHOT_ID_PREFIX = "snp_"
_ID_HEX_LEN = 16


class SnapshotIntegrityError(RuntimeError):
    """Raised when stored bytes no longer match their recorded hash."""


class SnapshotManifest(BaseModel):
    """Metadata for one stored payload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    snapshot_id: str
    source_id: str
    url: str
    retrieved_at: datetime
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    media_type: str | None = None
    licence: str | None = None
    filename: str


class SnapshotStore:
    """Filesystem store: ``raw/<sha256><suffix>`` plus ``manifests/<snapshot_id>.json``."""

    def __init__(self, root: Path) -> None:
        self._raw = root / "raw"
        self._manifests = root / "manifests"
        self._raw.mkdir(parents=True, exist_ok=True)
        self._manifests.mkdir(parents=True, exist_ok=True)

    def put(
        self,
        payload: bytes,
        *,
        source_id: str,
        url: str,
        suffix: str,
        media_type: str | None = None,
        licence: str | None = None,
        retrieved_at: datetime | None = None,
    ) -> SnapshotManifest:
        """Store ``payload`` idempotently. Identical bytes return the existing manifest."""
        sha = hashlib.sha256(payload).hexdigest()
        snapshot_id = SNAPSHOT_ID_PREFIX + sha[:_ID_HEX_LEN]
        manifest_path = self._manifests / f"{snapshot_id}.json"
        if manifest_path.exists():
            return self.manifest(snapshot_id)

        filename = f"{sha}{suffix}"
        (self._raw / filename).write_bytes(payload)
        manifest = SnapshotManifest(
            snapshot_id=snapshot_id,
            source_id=source_id,
            url=url,
            retrieved_at=retrieved_at or datetime.now(UTC),
            sha256=sha,
            size_bytes=len(payload),
            media_type=media_type,
            licence=licence,
            filename=filename,
        )
        manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        return manifest

    def manifest(self, snapshot_id: str) -> SnapshotManifest:
        """Load the manifest for ``snapshot_id``."""
        path = self._manifests / f"{snapshot_id}.json"
        return SnapshotManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))

    def read_bytes(self, snapshot_id: str) -> bytes:
        """Return stored bytes after verifying them against the manifest hash."""
        manifest = self.manifest(snapshot_id)
        payload = (self._raw / manifest.filename).read_bytes()
        if hashlib.sha256(payload).hexdigest() != manifest.sha256:
            msg = f"{snapshot_id}: stored bytes do not match recorded sha256"
            raise SnapshotIntegrityError(msg)
        return payload

    def path(self, snapshot_id: str) -> Path:
        """Filesystem path of the raw payload (for readers such as DuckDB)."""
        return self._raw / self.manifest(snapshot_id).filename

    def list_manifests(self, source_id: str | None = None) -> list[SnapshotManifest]:
        """All manifests, optionally for one source, oldest first."""
        manifests = [
            SnapshotManifest.model_validate(json.loads(p.read_text(encoding="utf-8")))
            for p in self._manifests.glob(f"{SNAPSHOT_ID_PREFIX}*.json")
        ]
        if source_id is not None:
            manifests = [m for m in manifests if m.source_id == source_id]
        return sorted(manifests, key=lambda m: m.retrieved_at)
