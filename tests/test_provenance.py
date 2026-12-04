"""Provenance bundles: capture, W3C PROV graph, tamper detection and replay."""

import json
from pathlib import Path

import pytest
from prov.model import ProvDocument
from typer.testing import CliRunner

from maguta.analytics.registry import UnknownAnalysisError, run_analysis
from maguta.cli import app
from maguta.config import get_settings
from maguta.core.result import Result
from maguta.core.snapshot import SnapshotIntegrityError, SnapshotStore
from maguta.provenance.bundle import (
    BundleError,
    capture,
    read_bundle,
    replay,
    to_prov,
    write_bundle,
)
from maguta.warehouse import MissingSnapshotError, build_warehouse, lineage_pins
from tests.staging_fixtures import FEWSNET_IPC_CSV, populate_store

PARAMS = {"scenario": "CS"}


def _prov_type(element: dict) -> str:  # type: ignore[type-arg]
    value = element.get("prov:type", "")
    return str(value["$"] if isinstance(value, dict) else value)


@pytest.fixture
def built(tmp_path: Path) -> tuple[SnapshotStore, Path]:
    store = populate_store(tmp_path / "data")
    db = tmp_path / "data" / "maguta.duckdb"
    build_warehouse(store, db)
    return store, db


@pytest.fixture
def bundle(built: tuple[SnapshotStore, Path], tmp_path: Path) -> Path:
    store, db = built
    return write_bundle(capture("districts", PARAMS, db), store, tmp_path / "b.json")


def _edit(path: Path, change: object) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    change(payload)  # type: ignore[operator]
    path.write_text(json.dumps(payload), encoding="utf-8")


# ---------- registry and pins ----------
def test_registry_runs_and_refuses_unknown(built: tuple[SnapshotStore, Path]) -> None:
    _, db = built
    results = run_analysis("districts", PARAMS, db)
    assert {r.location for r in results} >= {"ZW"}
    with pytest.raises(
        UnknownAnalysisError, match="known: alps, districts, forecast, need, prices, rainfall"
    ):
        run_analysis("nowcast", {}, db)
    need = run_analysis("need", {}, db)  # FEWS NET's national ranges, both bounds
    assert need
    assert {r.location for r in need} == {"ZW"}
    assert {r.indicator.rsplit(".", 1)[1] for r in need} == {"low", "high"}


def test_build_with_pins_ignores_newer_snapshots(
    built: tuple[SnapshotStore, Path], tmp_path: Path
) -> None:
    store, db = built
    pins = lineage_pins(db)
    newer = FEWSNET_IPC_CSV.replace(",Collected,2.0,", ",Collected,3.0,", 1)
    assert newer != FEWSNET_IPC_CSV
    store.put(newer.encode(), source_id="fewsnet_ipc_zwe", url="u", suffix=".csv")
    latest = build_warehouse(store, tmp_path / "latest.duckdb")
    pinned = build_warehouse(store, tmp_path / "pinned.duckdb", pins=pins)
    assert latest.lineage["fewsnet_ipc_zwe"] != pins["fewsnet_ipc_zwe"]
    assert pinned.lineage == pins


def test_build_refuses_a_source_missing_from_pins(
    built: tuple[SnapshotStore, Path], tmp_path: Path
) -> None:
    store, db = built
    pins = {k: v for k, v in lineage_pins(db).items() if k != "cod_ps_zwe"}
    with pytest.raises(MissingSnapshotError, match="cod_ps_zwe"):
        build_warehouse(store, tmp_path / "x.duckdb", pins=pins)


# ---------- bundle and PROV ----------
def test_bundle_round_trips(bundle: Path, built: tuple[SnapshotStore, Path]) -> None:
    _, db = built
    run = read_bundle(bundle)
    assert run.analysis == "districts"
    assert run.pins == lineage_pins(db)
    assert {r.output_id for r in run.results} == {
        r.output_id for r in run_analysis("districts", PARAMS, db)
    }
    assert run.run_id.startswith("run_")


def test_prov_graph_is_valid_w3c_prov(bundle: Path) -> None:
    payload = json.loads(bundle.read_text(encoding="utf-8"))
    doc = ProvDocument.deserialize(content=json.dumps(payload["prov"]), format="json")
    records = {type(r).__name__ for r in doc.get_records()}
    assert {
        "ProvEntity",
        "ProvActivity",
        "ProvAgent",
        "ProvGeneration",
        "ProvUsage",
        "ProvDerivation",
    } <= records
    entities = payload["prov"]["entity"]
    results = [e for e in entities.values() if _prov_type(e) == "maguta:Result"]
    assert len(results) == len(payload["run"]["results"])
    assert all("yp:rule" in e and "yp:rule_inputs" in e for e in results)
    snapshots = [k for k, e in entities.items() if _prov_type(e) == "maguta:Snapshot"]
    assert len(snapshots) == len(payload["run"]["pins"])


def test_to_prov_links_results_to_input_snapshots(built: tuple[SnapshotStore, Path]) -> None:
    store, db = built
    run = capture("districts", PARAMS, db)
    serialized = json.loads(to_prov(run, store).serialize(format="json"))
    derivations = serialized["wasDerivedFrom"].values()
    first = run.results[0]
    used = {
        d["prov:usedEntity"]
        for d in derivations
        if d["prov:generatedEntity"] == f"maguta:{first.output_id}"
    }
    assert used == {f"maguta:{s}" for s in first.inputs}


# ---------- tamper detection ----------
def test_edited_result_is_detected(bundle: Path) -> None:
    _edit(bundle, lambda p: p["run"]["results"][0].update(value=5.0))
    with pytest.raises(BundleError, match="was edited"):
        read_bundle(bundle)


def test_other_files_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    path.write_text(json.dumps({"format": "something-else", "version": 1}), encoding="utf-8")
    with pytest.raises(BundleError, match="not a maguta-bundle v1"):
        read_bundle(path)


# ---------- replay ----------
def test_replay_reproduces_every_figure(
    bundle: Path, built: tuple[SnapshotStore, Path], tmp_path: Path
) -> None:
    store, _ = built
    report = replay(bundle, store, tmp_path)
    assert report.ok
    assert report.matched
    assert not report.missing
    assert not report.unexpected


def test_replay_reports_a_figure_that_does_not_reproduce(
    bundle: Path, built: tuple[SnapshotStore, Path], tmp_path: Path
) -> None:
    def forge(payload: dict) -> None:  # type: ignore[type-arg]
        fields = {k: v for k, v in payload["run"]["results"][0].items() if k != "output_id"}
        fields["value"] = 5.0  # a different figure with a self consistent id
        forged = Result.model_validate(fields)
        payload["run"]["results"][0] = forged.model_dump(mode="json")

    _edit(bundle, forge)
    store, _ = built
    report = replay(bundle, store, tmp_path)
    assert not report.ok
    assert len(report.missing) == 1
    assert len(report.unexpected) == 1


def test_replay_detects_a_corrupted_snapshot(
    bundle: Path, built: tuple[SnapshotStore, Path], tmp_path: Path
) -> None:
    store, _ = built
    snapshot_id = read_bundle(bundle).pins["fewsnet_ipc_zwe"]
    store.path(snapshot_id).write_bytes(b"tampered")
    with pytest.raises(SnapshotIntegrityError):
        replay(bundle, store, tmp_path)


# ---------- CLI ----------
def test_cli_bundle_and_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAGUTA_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    runner = CliRunner()
    populate_store(tmp_path)
    assert runner.invoke(app, ["build"]).exit_code == 0
    path = tmp_path / "districts.json"
    written = runner.invoke(app, ["districts", "--bundle", str(path)])
    assert written.exit_code == 0, written.output
    assert "bundle" in written.output

    ok = runner.invoke(app, ["replay", str(path)])
    assert ok.exit_code == 0, ok.output
    assert "0 missing, 0 unexpected" in ok.output

    _edit(path, lambda p: p["run"]["results"][0].update(value=5.0))
    tampered = runner.invoke(app, ["replay", str(path)])
    assert tampered.exit_code == 1
    assert "was edited" in tampered.output
    get_settings.cache_clear()
