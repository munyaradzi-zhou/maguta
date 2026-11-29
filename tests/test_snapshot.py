import hashlib
from pathlib import Path

import pytest

from maguta.core import SnapshotIntegrityError, SnapshotStore


@pytest.fixture
def store(tmp_path: Path) -> SnapshotStore:
    return SnapshotStore(tmp_path / "snapshots")


def _put(store: SnapshotStore, payload: bytes = b"a,b\n1,2\n") -> str:
    return store.put(
        payload, source_id="src", url="https://example.org/x.csv", suffix=".csv"
    ).snapshot_id


def test_put_and_read_round_trip(store: SnapshotStore) -> None:
    snapshot_id = _put(store)
    assert store.read_bytes(snapshot_id) == b"a,b\n1,2\n"


def test_snapshot_id_derives_from_content(store: SnapshotStore) -> None:
    payload = b"content"
    manifest = store.put(payload, source_id="src", url="u", suffix=".csv")
    assert manifest.sha256 == hashlib.sha256(payload).hexdigest()
    assert manifest.snapshot_id == "snp_" + manifest.sha256[:16]
    assert manifest.size_bytes == len(payload)


def test_put_is_idempotent(store: SnapshotStore) -> None:
    first = store.put(b"same", source_id="src", url="u1", suffix=".csv")
    second = store.put(b"same", source_id="src", url="u2", suffix=".csv")
    assert second == first
    assert len(store.list_manifests()) == 1


def test_different_content_gives_different_ids(store: SnapshotStore) -> None:
    assert _put(store, b"one") != _put(store, b"two")


def test_tampering_is_detected(store: SnapshotStore) -> None:
    snapshot_id = _put(store)
    store.path(snapshot_id).write_bytes(b"tampered")
    with pytest.raises(SnapshotIntegrityError):
        store.read_bytes(snapshot_id)


def test_list_manifests_filters_by_source(store: SnapshotStore) -> None:
    store.put(b"x", source_id="a", url="u", suffix=".csv")
    store.put(b"y", source_id="b", url="u", suffix=".csv")
    assert [m.source_id for m in store.list_manifests("a")] == ["a"]
