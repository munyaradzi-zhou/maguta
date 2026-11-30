"""Provenance for an agent answer: question, tool calls, cited figures, as W3C PROV.

An answer bundle links the answer to the Results it cites, and each Result to the
analysis run bundle that produced it, so the chain continues down to source snapshots:

    answer ──wasGeneratedBy── ask ──used── tool call ──used── result ──bundle──▶ run bundle
    ask ──wasAssociatedWith── chat model, maguta software
    answer ──wasGeneratedBy── verify ──used── each cited result (claim ledger, outcome)
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from prov.model import ProvDocument

from maguta.agent.lookup import Answer
from maguta.provenance.bundle import MAGUTA_NS, YPROV_NS

ANSWER_FORMAT = "maguta-answer"
ANSWER_VERSION = 2  # 2: verification activity, outcome, claim ledger


def answer_id(answer: Answer) -> str:
    payload = json.dumps({"q": answer.question, "a": answer.text}, sort_keys=True)
    return "ans_" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def answer_prov(answer: Answer, created_at: datetime) -> ProvDocument:
    doc = ProvDocument()
    doc.add_namespace("maguta", MAGUTA_NS)
    doc.add_namespace("yp", YPROV_NS)
    aid = answer_id(answer)
    software = doc.agent(
        f"maguta:software/maguta-{version('maguta')}", {"prov:type": "prov:SoftwareAgent"}
    )
    model = doc.agent(f"maguta:model/{answer.model}", {"prov:type": "prov:SoftwareAgent"})
    ask = doc.activity(
        f"maguta:ask/{aid}",
        startTime=created_at,
        other_attributes={"maguta:question": answer.question, "maguta:tokens": answer.tokens},
    )
    doc.wasAssociatedWith(ask, software)
    doc.wasAssociatedWith(ask, model)
    entity = doc.entity(
        f"maguta:{aid}",
        {
            "prov:type": "maguta:Answer",
            "prov:value": answer.text,
            "maguta:verified": answer.verified,
            "maguta:outcome": answer.outcome,
        },
    )
    doc.wasGeneratedBy(entity, ask)
    claims = answer.ledger.claims if answer.ledger else []
    verify = doc.activity(
        f"maguta:verify/{aid}",
        other_attributes={
            "yp:rule": "claim_ledger",
            "maguta:outcome": answer.outcome,
            "maguta:claims": len(claims),
            "maguta:claims_failed": sum(not c.ok for c in claims),
            "maguta:claims_unchecked": sum(not c.checked for c in claims),
            "maguta:removed": len(answer.removed),
            "maguta:caveats": len(answer.caveats),
        },
    )
    doc.wasInformedBy(verify, ask)
    doc.wasGeneratedBy(entity, verify)

    results = {}
    for output_id, figure in answer.figures.items():
        kind = "maguta:Passage" if "passage_id" in figure else "maguta:Result"
        attributes: dict[str, Any] = {"prov:type": kind}
        for key in (
            "indicator",
            "value",
            "unit",
            "period_start",
            "period_end",
            "method",
            "report",
            "url",
            "month",
            "section",
            "snapshot_id",
        ):
            if figure.get(key) is not None:
                attributes[f"maguta:{key}"] = figure[key]
        if figure.get("bundles"):
            attributes["maguta:bundle"] = " ".join(figure["bundles"])
        results[output_id] = doc.entity(f"maguta:{output_id}", attributes)
        doc.wasDerivedFrom(entity, results[output_id])
        doc.used(verify, results[output_id])

    for n, use in enumerate(answer.tool_uses):
        call = doc.activity(
            f"maguta:tool/{aid}/{n}",
            other_attributes={
                "yp:rule": use.name,
                "yp:rule_inputs": json.dumps(use.arguments, sort_keys=True),
            },
        )
        doc.wasInformedBy(ask, call)
        for output_id in use.output_ids:
            if output_id in results:
                doc.used(call, results[output_id])
    return doc


def answer_bundle(answer: Answer, plan: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The answer bundle; ``plan`` lists the steps of a planned answer."""
    created_at = datetime.now(UTC)
    return {
        "format": ANSWER_FORMAT,
        "version": ANSWER_VERSION,
        "answer_id": answer_id(answer),
        "question": answer.question,
        "answer": answer.text,
        "verified": answer.verified,
        "cited": list(answer.cited),
        "figures": answer.figures,
        "tool_uses": [
            {"name": u.name, "arguments": u.arguments, "output_ids": list(u.output_ids)}
            for u in answer.tool_uses
        ],
        "problems": answer.problems,
        "outcome": answer.outcome,
        "removed": answer.removed,
        "caveats": answer.caveats,
        "ledger": answer.ledger.to_json() if answer.ledger else None,
        "plan": plan or [],
        "model": answer.model,
        "tokens": answer.tokens,
        "created_at": created_at.isoformat(),
        "prov": json.loads(answer_prov(answer, created_at).serialize(format="json")),
    }


def write_answer_bundle(
    answer: Answer, path: Path, plan: list[dict[str, Any]] | None = None
) -> Path:
    """Write the answer bundle; ``plan`` lists the steps of a planned answer."""
    payload = answer_bundle(answer, plan)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1, sort_keys=True, default=str), encoding="utf-8")
    return path
