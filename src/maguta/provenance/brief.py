"""Provenance for a brief: the brief, its figures and their runs, as W3C PROV.

brief ──wasGeneratedBy── compose ──used── each figure
brief ──wasDerivedFrom── each Result (maguta:bundle → its run bundle) and passage
derived figure ──wasDerivedFrom── the Results it counts (yp:rule records how)
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from prov.model import ProvDocument

from maguta.briefs.compose import Brief
from maguta.core.snapshot import SnapshotStore
from maguta.knowledge.reports import parse_report, passages
from maguta.provenance.bundle import MAGUTA_NS, YPROV_NS, BundleError, replay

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


@dataclass
class BriefReplay:
    """What replaying a brief's bundle found, figure by figure."""

    brief_id: str
    reproduced: list[str] = field(default_factory=list)  # Results rerun from their snapshots
    recounted: list[str] = field(default_factory=list)  # derived counts recomputed
    passages: list[str] = field(default_factory=list)  # passages found in their snapshot
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def replay_brief(path: Path, store: SnapshotStore, workdir: Path, root: Path) -> BriefReplay:
    """Replay every figure a brief shows.

    - a Result: its run bundle is replayed (warehouse rebuilt from the pinned snapshots,
      analysis rerun) and the Result's id must be among those reproduced;
    - a derived count: its id must hash from its rule and inputs, every input must be in
      the brief, and its value must equal their number;
    - a passage: the report snapshot it names is parsed again and must yield a passage
      with the same id (the id hashes snapshot, section and text).

    ``root`` is where the bundle paths recorded in figures (data/bundles/...) resolve.
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("format") != BRIEF_FORMAT:
        msg = f"{path} is not a brief bundle"
        raise BundleError(msg)
    out = BriefReplay(str(payload["brief_id"]))
    figures: dict[str, dict[str, Any]] = payload["brief"]["figures"]
    _replay_results(figures, out, store, workdir, root)
    _recount(figures, out)
    _find_passages(figures, out, store)
    return out


def _replay_results(
    figures: dict[str, dict[str, Any]],
    out: BriefReplay,
    store: SnapshotStore,
    workdir: Path,
    root: Path,
) -> None:
    runs: dict[str, set[str]] = {}
    for fid, f in figures.items():
        if fid.startswith("res_"):
            if not f.get("bundles"):
                out.problems.append(f"{fid}: no run bundle recorded")
            for bundle in f.get("bundles") or ():
                runs.setdefault(str(bundle), set()).add(fid)
    for bundle, ids in sorted(runs.items()):
        try:
            report = replay(root / bundle, store, workdir)
        except (BundleError, OSError, ValueError) as exc:
            out.problems.append(f"{bundle}: {exc}")
            continue
        for i in sorted(ids):
            if i in report.matched:
                out.reproduced.append(i)
            else:
                out.problems.append(f"{i}: not reproduced by {bundle}")


def _recount(figures: dict[str, dict[str, Any]], out: BriefReplay) -> None:
    for fid, f in figures.items():
        if not fid.startswith("drv_"):
            continue
        inputs = list(f.get("derived_from") or [])
        digest = hashlib.sha256(json.dumps([f["rule"], sorted(inputs)]).encode()).hexdigest()
        missing = [i for i in inputs if i not in figures]
        if f"drv_{digest[:16]}" != fid:
            out.problems.append(f"{fid}: does not hash from its rule and inputs")
        elif missing:
            out.problems.append(f"{fid}: inputs not in the brief: {', '.join(missing)}")
        elif f["value"] != len(inputs):
            out.problems.append(f"{fid}: value {f['value']} but {len(inputs)} inputs")
        else:
            out.recounted.append(fid)


def _find_passages(
    figures: dict[str, dict[str, Any]], out: BriefReplay, store: SnapshotStore
) -> None:
    for fid, f in figures.items():
        if not fid.startswith("psg_"):
            continue
        try:
            html = store.read_bytes(str(f["snapshot_id"])).decode("utf-8", errors="replace")
            found = passages(parse_report(html, str(f["url"]), str(f["snapshot_id"])), [])
        except (OSError, ValueError, KeyError) as exc:
            out.problems.append(f"{fid}: report snapshot unreadable ({exc})")
            continue
        if fid in {p.passage_id for p in found}:
            out.passages.append(fid)
        else:
            out.problems.append(f"{fid}: not in report snapshot {f['snapshot_id']}")
