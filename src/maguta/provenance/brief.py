"""Provenance for a brief: the brief, its figures and their runs, as W3C PROV.

brief ──wasGeneratedBy── compose ──used── each figure
brief ──wasDerivedFrom── each Result (maguta:bundle → its run bundle) and passage
derived figure ──wasDerivedFrom── the Results it counts (yp:rule records how)
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from prov.model import ProvDocument

from maguta.briefs.compose import Brief
from maguta.provenance.bundle import MAGUTA_NS, YPROV_NS

BRIEF_FORMAT = "maguta-brief"
BRIEF_VERSION = 1


def brief_id(brief: Brief) -> str:
    payload = json.dumps(brief.to_json(), sort_keys=True, default=str)
    return "brf_" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def brief_prov(brief: Brief, created_at: datetime) -> ProvDocument:
    doc = ProvDocument()
    doc.add_namespace("maguta", MAGUTA_NS)
    doc.add_namespace("yp", YPROV_NS)
    bid = brief_id(brief)
    software = doc.agent(
        f"maguta:software/maguta-{version('maguta')}", {"prov:type": "prov:SoftwareAgent"}
    )
    compose = doc.activity(
        f"maguta:compose/{bid}", startTime=created_at, other_attributes={"yp:rule": "brief@1"}
    )
    doc.wasAssociatedWith(compose, software)
    entity = doc.entity(
        f"maguta:{bid}",
        {"prov:type": "maguta:Brief", "maguta:country": brief.country, "maguta:month": brief.month},
    )
    doc.wasGeneratedBy(entity, compose)
    nodes = {}
    for fid, f in brief.figures.items():
        kind = (
            "maguta:Passage"
            if "passage_id" in f
            else "maguta:DerivedFigure"
            if "rule" in f
            else "maguta:Result"
        )
        attrs: dict[str, Any] = {"prov:type": kind}
        for key in ("indicator", "value", "unit", "period_start", "period_end", "url", "month"):
            if f.get(key) is not None:
                attrs[f"maguta:{key}"] = f[key]
        if f.get("bundles"):
            attrs["maguta:bundle"] = " ".join(f["bundles"])
        if "rule" in f:
            attrs["yp:rule"] = f["rule"]
        nodes[fid] = doc.entity(f"maguta:{fid}", attrs)
        doc.used(compose, nodes[fid])
        doc.wasDerivedFrom(entity, nodes[fid])
    for fid, f in brief.figures.items():
        for source in f.get("derived_from", ()):
            if source in nodes:
                doc.wasDerivedFrom(nodes[fid], nodes[source])
    return doc


def write_brief_bundle(brief: Brief, path: Path) -> Path:
    created_at = datetime.now(UTC)
    payload = {
        "format": BRIEF_FORMAT,
        "version": BRIEF_VERSION,
        "brief_id": brief_id(brief),
        "created_at": created_at.isoformat(),
        "brief": brief.to_json(),
        "prov": json.loads(brief_prov(brief, created_at).serialize(format="json")),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=1, sort_keys=True, default=str), encoding="utf-8", newline="\n"
    )
    return path
