"""Core contracts shared by every layer: computed results and content addressed snapshots."""

from maguta.core.result import Period, Result
from maguta.core.snapshot import SnapshotIntegrityError, SnapshotManifest, SnapshotStore

__all__ = ["Period", "Result", "SnapshotIntegrityError", "SnapshotManifest", "SnapshotStore"]
