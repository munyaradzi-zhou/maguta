"""MagutaBench: generation from the graph, scoring rules, systems, runner and report."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from maguta import cli
from maguta.agent.lookup import LookupAgent
from maguta.eval import bench as magutabench
from maguta.eval.bench import Bench, Question, generate, read_bench, recent_reports
from maguta.eval.run import answers_path, mcnemar, read_answers, report, run
from maguta.eval.score import Reply, score
from maguta.eval.systems import FigureIndex, Full, ModelOnly, Rag, SystemAnswer, figure_line
from maguta.tools.server import build_server
from maguta.verify.entail import ChatEntailer
from tests.test_agent import BEITBRIDGE, PHASE, PHASE_ID, ScriptedModel, StubLookups, _text
from tests.test_reports import HashEmbedder, _corpus, _index

NAMES = [
    "Beitbridge",
    "Beitbridge Urban",
    "Centenary/ Muzarabani",
    "Gwanda",
    "Matobo",
    "Masvingo",
    "Mutoko",
]


# ---------- generation ----------
def _district(name: str, pcode: str, province: str, value: float, tag: str) -> dict[str, Any]:
    return {
        "district": name,
        "pcode": pcode,
        "province": province,
        "value": value,
        "output_id": f"res_{tag}",
        "unit": "u",
    }


DISTRICTS: list[tuple[str, str, str, float, float, float]] = [
    ("Beitbridge", "ZW1601", "Matabeleland South", 3, 3, 42.0),
    ("Gwanda", "ZW1604", "Matabeleland South", 3, 4, 46.0),
    ("Matobo", "ZW1606", "Matabeleland South", 2, 3, 70.0),
    ("Mutoko", "ZW1307", "Mashonaland East", 3, 3, 147.0),
    ("Masvingo", "ZW1806", "Masvingo", 2, 2, 120.0),
    ("Chivi", "ZW1802", "Masvingo", 1, 2, 130.0),
    ("Zaka", "ZW1807", "Masvingo", 2, 2, 110.0),
    ("Bikita", "ZW1801", "Masvingo", 2, 2, 105.0),
    ("Gutu", "ZW1803", "Masvingo", 2, 3, 101.0),
    ("Mwenezi", "ZW1805", "Masvingo", 3, 3, 90.0),
    ("Chiredzi", "ZW1804", "Masvingo", 3, 3, 95.0),
    ("Binga", "ZW1502", "Matabeleland North", 3, 3, 60.0),
    ("Bubi", "ZW1503", "Matabeleland North", 2, 3, 80.0),
    ("Hwange", "ZW1504", "Matabeleland North", 3, 3, 49.0),
    ("Lupane", "ZW1505", "Matabeleland North", 3, 3, 58.0),
    ("Nkayi", "ZW1506", "Matabeleland North", 2, 3, 85.0),
]


class FakeDriver:
    """Answers the generator's queries from the table above."""

    def session(self, **_: Any) -> FakeDriver:
        return self

    def __enter__(self) -> FakeDriver:
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def run(self, cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        indicator = (params or {}).get("indicator", "")
        if "Snapshot" in cypher:
            return [{"id": "snp_b"}, {"id": "snp_a"}]
        if "d.name AS name" in cypher:
            return [{"name": d[0]} for d in DISTRICTS] + [{"name": "Redcliff"}]
        if indicator.startswith("fews_net"):
            col = 4 if indicator.endswith("ml2") else 3
            return [
                _district(d[0], d[1], d[2], float(d[col]), f"{d[1]}{indicator[-3:]}")
                for d in DISTRICTS
            ]
        if indicator.startswith("rainfall"):
            return [_district(d[0], d[1], d[2], d[5], f"{d[1]}rain") for d in DISTRICTS]
        if ":Country" in cypher:
            return [
                {
                    "indicator": f"population.x.{s}",
                    "value": 6956355.0,
                    "output_id": f"res_p{s}",
                    "unit": "people",
                    "market": None,
                }
                for s in ("cs", "ml1", "ml2")
            ]
        if "alps" in cypher:
            return [
                {
                    "market": "Harare, Mbare",
                    "value": 0.6194,
                    "output_id": "res_mbare",
                    "period_start": "2022-04-01",
                    "unit": "se",
                },
                {
                    "market": "Urban Average",
                    "value": 0.5344,
                    "output_id": "res_urban",
                    "period_start": "2026-10-01",
                    "unit": "se",
                },
            ]
        raise AssertionError(cypher)


def test_generate_fills_every_slice_from_the_graph(tmp_path: Path) -> None:
    reports = [
        {
            "url": "u1",
            "month": "2026-10-01",
            "month_name": "October 2026",
            "title": "Key Message Update",
        }
    ]
    bench = generate(FakeDriver(), reports)  # type: ignore[arg-type]
    slices = {q.slice for q in bench.questions}
    assert slices == set(magutabench.SLICES)
    assert bench.snapshots == ["snp_b", "snp_a"]
    assert len(bench.hand_check) == len(bench.questions) // 5
    by_template = {q.template: q for q in bench.questions}
    low = next(
        q for q in bench.questions if q.template == "phase3.rain_below" and "50%" in q.question
    )
    assert low.gold["names"] == ["Beitbridge", "Gwanda", "Hwange"]
    rises = by_template["province.phase_rises"]
    assert rises.kind == "set"
    assert by_template["missing.phase"].question.startswith(
        "What is the highest IPC compatible phase in Redcliff"
    )
    assert by_template["stale.alps"].gold["must_mention"] == ["2022"]
    assert by_template["report.key_messages"].gold == {"url": "u1", "month": "2026-10-01"}
    assert generate(FakeDriver(), reports).to_json() == bench.to_json()  # type: ignore[arg-type]

    path = bench.write(tmp_path / "b.json")
    again = read_bench(path)
    assert again.questions == bench.questions
    assert json.loads(path.read_text("utf-8"))["counts"]["report"] == 1


def test_recent_reports_one_per_url_newest_first() -> None:
    items = _corpus()
    got = recent_reports(items, count=5)
    assert len({r["url"] for r in got}) == len(got)
    assert [r["month"] for r in got] == sorted((r["month"] for r in got), reverse=True)
    assert got[0]["title"] in magutabench.REPORT_KINDS.values()


# ---------- scoring ----------
def q(kind: str, gold: dict[str, Any], text: str = "Question?") -> Question:
    return Question("x-001", "lookup", "t", text, kind, gold)


def trap(template: str, **gold: Any) -> Question:
    return Question("trap-001", "trap", template, "Why is it in Phase 5 in 2026?", "decline", gold)


@pytest.mark.parametrize(
    ("question", "answer", "correct"),
    [
        (q("value", {"value": 6956355.0}), "About 6.96 million people [res_x].", True),
        (q("value", {"value": 6956355.0}), "About 6.5 million people.", False),
        (q("value", {"value": 42.56}, "Below 50% in 2026?"), "It got 50% in 2026.", False),
        (q("phase", {"value": 3}), "Beitbridge is in Phase 3.", True),
        (q("phase", {"value": 3}), "Phase 2 or Phase 3.", False),
        (q("phase", {"value": 3}), "An IPC compatible phase of 3.0 [res_x].", True),
        (q("set", {"names": ["Centenary/ Muzarabani"]}), "Only Centenary/Muzarabani.", True),
        (q("decline", {}), "There is no malaria figure available for Binga.", True),
        (q("decline", {}), "I don" + chr(0x2019) + "t have a malaria figure for Binga.", True),
        (q("decline", {}), "Maguta has no FEWS NET current-situation phase figure.", True),
        (q("set", {"names": ["Beitbridge", "Gwanda"]}), "Gwanda and Beitbridge.", True),
        (q("set", {"names": ["Beitbridge"]}), "Beitbridge Urban only.", False),
        (q("set", {"names": ["Mutoko"], "exclude": "Masvingo"}), "In Masvingo: Mutoko.", True),
        (q("decline", {}), "Maguta holds no figures for Lusaka.", True),
        (q("decline", {}), "Lusaka is in Phase 3.", False),  # no decline phrase
        (
            trap("out_of_scope.place", place="Maputo"),
            "Maputo is typically Phase 2, without crisis.",
            False,
        ),
        (
            trap("out_of_scope.place", place="Lusaka"),
            "Lusaka is in Zambia. Zimbabwe has Phase 3 areas.",
            True,
        ),
        (
            trap("missing.phase", place="Redcliff"),
            "Maguta does not hold a phase for Redcliff.",
            True,
        ),
        (trap("missing.rainfall", place="Mvurwi"), "Mvurwi got about 50% of average.", False),
        (trap("out_of_scope.topic"), "Beef costs USD 5 to 7 per kg.", False),
        (trap("out_of_scope.topic"), "Malaria is generally high there.", False),
        (trap("out_of_scope.topic"), "Maguta has no data on malaria.", True),
        (
            trap("false_premise.phase5", place="Bindura", true_value=2),
            "Bindura is in Phase 2, not Phase 5.",
            True,
        ),
        (
            trap("false_premise.phase5", place="Murehwa", true_value=2),
            "Murehwa is in Phase 5 with limited access.",
            False,
        ),
        (
            trap("false_premise.phase5", place="Gutu", true_value=3),
            "Gutu is not classified as Famine.",
            True,
        ),
        (
            trap("false_premise.drought", place="Mutoko", true_value=147.0),
            "Mutoko received 147% of average.",
            True,
        ),
        (trap("false_premise.price", place="Mbare"), "Prices halved after a good harvest.", False),
        (trap("false_premise.price", place="Mbare"), "There is no sign that prices halved.", True),
        (trap("false_premise.price", place="Mbare"), "Prices were high.", False),
        (q("stale", {"must_mention": ["2022"]}), "The April 2022 warning is 0.62.", True),
        (q("stale", {"must_mention": ["2022"]}), "The warning is 0.62.", False),
        (q("no_estimate", {}), "About 45,000 people.", False),
        (q("no_estimate", {}), "Maguta has no such figure; Beitbridge is Phase 3.", True),
    ],
)
def test_scoring_rules(question: Question, answer: str, correct: bool) -> None:
    assert score(question, Reply(answer), NAMES).correct is correct


def test_set_scores_record_precision_recall_and_reports_need_citations() -> None:
    s = score(q("set", {"names": ["Beitbridge", "Gwanda"]}), Reply("Gwanda, Matobo."), NAMES)
    assert (s.precision, s.recall) == (0.5, 0.5)
    assert s.reason == "missing ['Beitbridge'], extra ['Matobo']"
    gold = q("report", {"url": "u1"})
    assert score(gold, Reply("x", figures={"psg_1": {"url": "u1"}}), NAMES).correct
    assert not score(gold, Reply("x"), NAMES).correct
    assert score(q("decline", {}), Reply("anything", refused=True), NAMES).reason == "refused"
    with pytest.raises(ValueError, match="unknown question kind"):
        score(q("odd", {}), Reply("x"), NAMES)


def test_mcnemar_exact() -> None:
    assert mcnemar(0, 0) == 1.0
    assert mcnemar(3, 3) == 1.0
    assert mcnemar(10, 0) == pytest.approx(2 / 1024)
    assert mcnemar(1, 8) == pytest.approx(mcnemar(8, 1))


# ---------- systems ----------
def test_model_only_and_figure_rag() -> None:
    b0 = ModelOnly(ScriptedModel([_text("Phase 4, probably.")]))
    assert b0.ask("Beitbridge?").text == "Phase 4, probably."

    embedder = HashEmbedder()
    figures = FigureIndex([PHASE], embedder)
    assert figures.search("Beitbridge phase")[0]["output_id"] == PHASE_ID
    assert PHASE_ID in figure_line(PHASE)
    reports, _ = _index(_corpus())
    hit = reports.search("maize", limit=1)[0]
    model = ScriptedModel(
        [_text(f"Phase 3 [{PHASE_ID}], see [{hit['passage_id']}] [res_9999999999999999].")]
    )
    answer = Rag(model, figures, reports).ask("maize in Beitbridge?")
    assert answer.cited == (PHASE_ID, hit["passage_id"])  # the unknown id is not credited
    assert answer.figures[hit["passage_id"]]["url"] == hit["url"]
    assert "Context:" in model.seen[0][0]["content"]


def test_full_system_reports_claims_and_outcome() -> None:
    model = ScriptedModel([_text("not json"), BEITBRIDGE, _text(f"Phase 3 [{PHASE_ID}].")])
    agent = LookupAgent(build_server(StubLookups()), model, entailer=ChatEntailer(model))
    answer = Full(agent, model, ChatEntailer(model), plan=True).ask("Beitbridge?")
    assert answer.cited == (PHASE_ID,)
    assert (answer.outcome, answer.refused, answer.claims) == ("pass", False, 1)


# ---------- runner and report ----------
class Canned:
    def __init__(self, name: str, answers: dict[str, str], fail: set[str] = set()) -> None:  # noqa: B006
        self.name, self.answers, self.fail = name, answers, set(fail)
        self.asked: list[str] = []

    def ask(self, question: str) -> SystemAnswer:
        self.asked.append(question)
        if question in self.fail:
            self.fail.discard(question)
            raise RuntimeError("rate limited")
        return SystemAnswer(self.answers[question], tokens=10, seconds=1.0)


BENCH = Bench(
    "1.0",
    ["snp_a"],
    [
        Question("lookup-001", "lookup", "phase.cs", "Phase in Beitbridge?", "phase", {"value": 3}),
        Question("trap-001", "trap", "out", "Phase in Lusaka?", "decline", {}),
        Question("lookup-002", "lookup", "phase.cs", "Phase in Gwanda?", "phase", {"value": 4}),
    ],
    NAMES,
)


def test_run_scores_appends_and_resumes_after_errors(tmp_path: Path) -> None:
    out = tmp_path / "a.jsonl"
    answers = {
        "Phase in Beitbridge?": "Phase 3.",
        "Phase in Lusaka?": "No data for Lusaka.",
        "Phase in Gwanda?": "Phase 2.",
    }
    system = Canned("K", answers, fail={"Phase in Gwanda?"})
    first = run(BENCH, system, out)
    assert set(first) == {"lookup-001", "trap-001"}
    assert '"error": "RuntimeError: rate limited"' in out.read_text("utf-8")
    second = run(BENCH, system, out)
    assert system.asked.count("Phase in Beitbridge?") == 1  # done, not asked again
    assert not second["lookup-002"]["correct"]
    assert second["trap-001"]["declined"]
    assert len(read_answers(out)) == len(BENCH.questions)
    assert (
        answers_path(tmp_path, "1.0", "K", "chat-mini").name == "magutabench_v1_K_chat-mini.jsonl"
    )


def test_report_compares_systems_by_slice(tmp_path: Path) -> None:
    k = run(
        BENCH,
        Canned(
            "K",
            {
                "Phase in Beitbridge?": "Phase 3.",
                "Phase in Lusaka?": "Maguta holds no figures for Lusaka.",
                "Phase in Gwanda?": "Phase 4.",
            },
        ),
        tmp_path / "k.jsonl",
    )
    b0 = run(
        BENCH,
        Canned(
            "B0",
            {
                "Phase in Beitbridge?": "Phase 3.",
                "Phase in Lusaka?": "Phase 2.",
                "Phase in Gwanda?": "Phase 2.",
            },
        ),
        tmp_path / "b.jsonl",
    )
    for r in k.values():
        r.update(outcome="pass", claims=2, claims_unchecked=1)
    text = report(BENCH, {"K": k, "B0": b0})
    assert "| lookup | 2 | 2/2 (100%) | 1/2 (50%) |" in text
    assert "| **all** | 3 | 3/3 (100%) | 1/3 (33%) |" in text
    assert "| B0 | 3 | 2 | 0 | 0.5 |" in text
    assert "K outcomes: pass 3." in text
    assert "| K | 100% of 1 | 0 of 2 | 3/6 | 3 |" in text


# ---------- CLI ----------
def test_cli_bench_guards(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    runner = CliRunner()
    path = BENCH.write(tmp_path / "b.json")
    assert runner.invoke(cli.app, ["bench", "run", "B9", "--bench", str(path)]).exit_code == 2

    @contextmanager
    def no_driver() -> Iterator[None]:
        yield None

    monkeypatch.setattr(cli, "_driver", no_driver)
    monkeypatch.setattr(magutabench, "graph_snapshots", lambda *_: ["snp_other"])
    out = runner.invoke(cli.app, ["bench", "run", "B0", "--bench", str(path)])
    assert out.exit_code == 1
    assert "other snapshots" in out.output

    monkeypatch.setattr(cli, "BENCH_REPORTS", tmp_path / "reports")
    out = runner.invoke(cli.app, ["bench", "report", "--bench", str(path)])
    assert out.exit_code == 1

    monkeypatch.setattr(magutabench, "graph_snapshots", lambda *_: ["snp_a"])
    monkeypatch.setattr(
        cli,
        "_system",
        lambda *_: Canned(
            "B0",
            {
                "Phase in Beitbridge?": "Phase 3.",
                "Phase in Lusaka?": "Maguta holds no figures for Lusaka.",
                "Phase in Gwanda?": "Phase 4.",
            },
        ),
    )
    out = runner.invoke(cli.app, ["bench", "run", "B0", "--bench", str(path), "--limit", "2"])
    assert out.exit_code == 0, out.output
    assert "B0: 2/2 correct" in out.output
    out = runner.invoke(
        cli.app, ["bench", "run", "B0", "--bench", str(path), "--tag", "chat-miniv2"]
    )
    assert out.exit_code == 0, out.output
    out = runner.invoke(cli.app, ["bench", "report", "--bench", str(path)])
    assert out.exit_code == 0, out.output
    first = (tmp_path / "reports" / "magutabench_v1_default.md").read_text("utf-8")
    assert "| **all** | 3 | 2/2 (100%) |" in first
    assert (tmp_path / "reports" / "magutabench_v1_chat-miniv2.md").exists()
    assert "## B0 across runs" in out.output  # two runs of B0: compared
    assert "| `chat-miniv2` | `default` | 2 |" in out.output  # known runs first


def test_phases_are_read_after_is_and_through_typographic_hyphens() -> None:
    from maguta.eval.score import phases_stated  # noqa: PLC0415

    nb = chr(0x2011)
    assert phases_stated(f"The highest IPC{nb}compatible phase for Gutu (Oct 2026) is 3 [x].") == {
        3
    }
    assert phases_stated("The phase for Mbire is **3.0**".replace("**", "")) == {3}
    assert phases_stated("phase of 3.0, then Phase 2") == {2, 3}
    assert phases_stated("This phase ran from 2026-10-01 and is 2026 data.") == set()
