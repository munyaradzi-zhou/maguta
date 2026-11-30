from datetime import date
from pathlib import Path

import duckdb
import pytest

import maguta.warehouse
from maguta.core.snapshot import SnapshotStore
from maguta.staging.gazetteer import UnresolvedNameError
from maguta.warehouse import MissingSnapshotError, build_warehouse
from tests.staging_fixtures import IPC_CSV, populate_store

TODAY = date(2026, 11, 29)


def test_build_creates_all_tables_with_lineage(tmp_path: Path) -> None:
    store = populate_store(tmp_path)
    db = tmp_path / "w.duckdb"
    report = build_warehouse(store, db, today=lambda: TODAY)

    assert report.tables == {
        "admin1": 3,
        "admin2": 4,
        "markets": 3,
        "prices": 4,
        "rainfall": 2,
        "ipc": 14,
        "fewsnet_ipc": 5,
        "fewsnet_prices": 5,
        "population": 4,
        "fewsnet_population": 4,
        "worldbank": 2,
        "faostat": 30,
    }
    with duckdb.connect(str(db), read_only=True) as con:
        lineage = con.execute(
            "SELECT source_id, snapshot_id FROM lineage WHERE table_name = 'prices' ORDER BY 1"
        ).fetchall()
        assert [s for s, _ in lineage] == ["cod_ab_zwe", "wfp_prices_zwe"]
        assert all(snap.startswith("snp_") for _, snap in lineage)
        checks = {row[0] for row in con.execute("SELECT check_id FROM quality_issues").fetchall()}
    assert "freshness.stale" in checks  # IPC fixture is from 2020
    assert "admin.missing_location" in checks
    assert "fewsnet.non_zone_units" in checks


def test_build_is_all_or_nothing(tmp_path: Path) -> None:
    db = tmp_path / "w.duckdb"
    build_warehouse(populate_store(tmp_path / "good"), db, today=lambda: TODAY)
    before = db.read_bytes()

    bad_ipc = IPC_CSV.replace("Midlands,Gweru", "Midlands,Atlantis")
    with pytest.raises(UnresolvedNameError, match="Atlantis"):
        build_warehouse(populate_store(tmp_path / "bad", ipc_zwe=bad_ipc), db, today=lambda: TODAY)

    assert db.read_bytes() == before


def test_build_requires_every_source(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path / "empty")
    with pytest.raises(MissingSnapshotError, match="maguta fetch cod_ab_zwe"):
        build_warehouse(store, tmp_path / "w.duckdb", today=lambda: TODAY)


def test_failed_write_leaves_no_partial_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(path: Path, *_: object) -> None:
        path.write_bytes(b"half written")
        raise RuntimeError("disk full")

    monkeypatch.setattr(maguta.warehouse, "_write", explode)
    db = tmp_path / "w.duckdb"
    with pytest.raises(RuntimeError, match="disk full"):
        build_warehouse(populate_store(tmp_path), db, today=lambda: TODAY)
    assert not db.exists()
    assert not db.with_suffix(".building.duckdb").exists()


def test_faostat_source_codes_match_the_registered_sources() -> None:
    from maguta.staging.quality import FAOSTAT_SOURCE_BY_CODE  # noqa: PLC0415
    from maguta.warehouse import FAOSTAT_SOURCES  # noqa: PLC0415

    assert {v: k for k, v in FAOSTAT_SOURCES.items()} == FAOSTAT_SOURCE_BY_CODE
