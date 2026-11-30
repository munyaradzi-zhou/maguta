"""Provenance bundles: W3C PROV for every figure, and replay that proves it.

A bundle records one analysis run: the analysis name and parameters, the snapshot of
every source the warehouse was built from (``pins``), the Results, and a W3C PROV-JSON
graph linking them:

    source ──used── retrieve ──generated──▶ snapshot ──used── build ──generated──▶ warehouse
    warehouse ──used── analysis ──generated──▶ result ──wasDerivedFrom──▶ snapshot(s)

Results also carry ``yp:rule`` (the method that produced them) and ``yp:rule_inputs``
(the snapshots it read), terms from the yProv4Agents vocabulary used in the yProv
ecosystem (HPCI Lab), so a figure can be re-derived from its record alone.

``replay`` rebuilds the warehouse from the pinned snapshots (each hash verified), reruns
the analysis, and compares output ids. A stored Result whose fields were edited no longer
matches its own id, so tampering is detected when the bundle is read.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from prov.model import ProvDocument
from pydantic import BaseModel, ConfigDict

from maguta.analytics.registry import run_analysis, run_country
from maguta.core.result import Result
from maguta.core.snapshot import SnapshotStore
from maguta.warehouse import build_warehouse, lineage_pins

BUNDLE_FORMAT = "maguta-bundle"
BUNDLE_VERSION = 1
MAGUTA_NS = "https://github.com/munyaradzi-zhou/maguta#"
YPROV_NS = "http://hpci-lab.org/yProv4Agents#"


class BundleError(ValueError):
    """The bundle is malformed, from another version, or has been edited."""


class AnalysisRun(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    analysis: str
    params: dict[str, str]
    pins: dict[str, str]
    results: tuple[Result, ...]
    maguta_version: str
    created_at: datetime

    @property
    def run_id(self) -> str:
        payload = json.dumps(
            {"analysis": self.analysis, "params": self.params, "pins": self.pins},
            sort_keys=True,
        )
        return "run_" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def capture(analysis: str, params: dict[str, str], db_path: Path) -> AnalysisRun:
    """Run an analysis against the warehouse and record everything needed to replay it."""
    return AnalysisRun(
        analysis=analysis,
        params=params,
        pins=lineage_pins(db_path),
        results=tuple(run_analysis(analysis, params, db_path)),
        maguta_version=version("maguta"),
        created_at=datetime.now(UTC),
    )


def to_prov(run: AnalysisRun, store: SnapshotStore) -> ProvDocument:
    doc = ProvDocument()
    doc.add_namespace("maguta", MAGUTA_NS)
    doc.add_namespace("yp", YPROV_NS)

    software = doc.agent(
        f"maguta:software/maguta-{run.maguta_version}",
        {"prov:type": "prov:SoftwareAgent", "maguta:version": run.maguta_version},
    )
    warehouse_id = hashlib.sha256(json.dumps(run.pins, sort_keys=True).encode()).hexdigest()[:16]
    build = doc.activity(f"maguta:build/{warehouse_id}")
    warehouse = doc.entity(f"maguta:warehouse/{warehouse_id}", {"prov:type": "maguta:Warehouse"})
    doc.wasGeneratedBy(warehouse, build)
    doc.wasAssociatedWith(build, software)

    snapshots = {}
    for source_id, snapshot_id in sorted(run.pins.items()):
        manifest = store.manifest(snapshot_id)
        source = doc.entity(f"maguta:source/{source_id}", {"prov:type": "maguta:DataSource"})
        snapshot = doc.entity(
            f"maguta:{snapshot_id}",
            {
                "prov:type": "maguta:Snapshot",
                "prov:location": manifest.url,
                "maguta:source_id": source_id,
                "maguta:sha256": manifest.sha256,
                "maguta:size_bytes": manifest.size_bytes,
                "maguta:licence": manifest.licence or "unknown",
            },
        )
        retrieve = doc.activity(f"maguta:retrieve/{snapshot_id}", endTime=manifest.retrieved_at)
        doc.used(retrieve, source)
        doc.wasGeneratedBy(snapshot, retrieve, manifest.retrieved_at)
        doc.used(build, snapshot)
        snapshots[snapshot_id] = snapshot

    analysis = doc.activity(
        f"maguta:analysis/{run.run_id}",
        startTime=run.created_at,
        other_attributes={
            "maguta:analysis": run.analysis,
            "maguta:params": json.dumps(run.params, sort_keys=True),
        },
    )
    doc.used(analysis, warehouse)
    doc.wasAssociatedWith(analysis, software)

    for result in run.results:
        entity = doc.entity(
            f"maguta:{result.output_id}",
            {
                "prov:type": "maguta:Result",
                "prov:value": result.value,
                "maguta:indicator": result.indicator,
                "maguta:unit": result.unit,
                "maguta:location": result.location,
                "maguta:period_start": result.period.start.isoformat(),
                "maguta:period_end": result.period.end.isoformat(),
                "yp:rule": result.method,
                "yp:rule_inputs": " ".join(result.inputs),
            },
        )
        doc.wasGeneratedBy(entity, analysis)
        for snapshot_id in result.inputs:
            if snapshot_id in snapshots:
                doc.wasDerivedFrom(entity, snapshots[snapshot_id])
    return doc


def write_bundle(run: AnalysisRun, store: SnapshotStore, path: Path) -> Path:
    payload: dict[str, Any] = {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "run": run.model_dump(mode="json"),
        "prov": json.loads(to_prov(run, store).serialize(format="json")),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1, sort_keys=True), encoding="utf-8")
    return path


def read_bundle(path: Path) -> AnalysisRun:
    """Load a bundle, refusing other formats and any Result edited after it was written."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("format") != BUNDLE_FORMAT or payload.get("version") != BUNDLE_VERSION:
        msg = f"{path} is not a {BUNDLE_FORMAT} v{BUNDLE_VERSION} file"
        raise BundleError(msg)
    run = dict(payload["run"])
    results = []
    for stored in run.pop("results"):
        fields = dict(stored)
        recorded = fields.pop("output_id")
        result = Result.model_validate(fields)
        if result.output_id != recorded:
            msg = f"result {recorded} was edited: its fields now hash to {result.output_id}"
            raise BundleError(msg)
        results.append(result)
    return AnalysisRun.model_validate({**run, "results": results})


@dataclass(frozen=True)
class ReplayReport:
    analysis: str
    matched: tuple[str, ...]
    missing: tuple[str, ...]  # recorded but not reproduced
    unexpected: tuple[str, ...]  # reproduced but not recorded

    @property
    def ok(self) -> bool:
        return not self.missing and not self.unexpected


def replay(path: Path, store: SnapshotStore, workdir: Path) -> ReplayReport:
    """Rebuild the warehouse from the bundle's snapshots, rerun the analysis, compare ids."""
    run = read_bundle(path)
    db = workdir / f"replay-{run.run_id}.duckdb"
    build_warehouse(store, db, pins=run.pins, country=run_country(run.params))
    recorded = {r.output_id for r in run.results}
    reproduced = {r.output_id for r in run_analysis(run.analysis, run.params, db)}
    return ReplayReport(
        analysis=run.analysis,
        matched=tuple(sorted(recorded & reproduced)),
        missing=tuple(sorted(recorded - reproduced)),
        unexpected=tuple(sorted(reproduced - recorded)),
    )
