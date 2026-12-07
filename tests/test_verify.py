"""Claim ledger, freshness gate, entailment and the pass / repair / refuse policy."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from typing import Any

import pytest
from prov.model import ProvDocument

from maguta.agent.lookup import REFUSAL, ModelTurn
from maguta.provenance.answer import write_answer_bundle
from maguta.verify.entail import ChatEntailer
from maguta.verify.freshness import max_age, months_between, stale_age
from maguta.verify.ledger import build_ledger, clauses, numbers, sentences
from maguta.verify.policy import Outcome, decide
from tests.test_agent import BEITBRIDGE, PHASE_ID, _agent, _text

AS_OF = date(2026, 11, 29)
A, B, M, P = (f"res_{c * 16}" for c in "abcd")
PSG = "psg_" + "e" * 16
RAIN = {
    "indicator": "rainfall.season_to_date_pct_of_average",
    "unit": "% of long term average (CHIRPS, WFP)",
    "period_start": "2026-10-01",
    "period_end": "2026-11-20",
}
SEEN: dict[str, dict[str, Any]] = {
    A: {**RAIN, "output_id": A, "value": 42.56, "pcode": "ZW1601", "place": "Beitbridge"},
    B: {**RAIN, "output_id": B, "value": 45.51, "pcode": "ZW1603", "place": "Matobo"},
    M: {
        "output_id": M,
        "indicator": "alps.maize_grain.retail",
        "value": 0.6194,
        "unit": "standard errors above seasonal trend (USD/kg)",
        "period_start": "2022-04-01",
        "period_end": "2022-04-30",
        "pcode": "ZW2101",
        "place": "Harare",
        "market": "Mbare",
        "months_behind_newest": 54,
    },
    P: {
        "output_id": P,
        "indicator": "price.maize_grain.retail",
        "value": 0.45,
        "unit": "USD/kg",
        "period_start": "2026-10-01",
        "period_end": "2026-10-31",
        "pcode": "ZW2101",
        "place": "Harare",
        "market": "Mbare",
    },
    PSG: {
        "output_id": PSG,
        "passage_id": PSG,
        "text": "Between 2.0 and 2.5 million people are expected to face Crisis outcomes "
        "through the 2023/24 lean season, as El Niño cuts the harvest in the south.",
        "report": "Zimbabwe Key Message Update",
        "month": "2024-02-01",
    },
}


def problems(text: str, question: str = "") -> list[str]:
    return build_ledger(text, SEEN, question, AS_OF).problems()


# ---------- parsing ----------
def test_sentences_join_back_and_keep_decimals_and_trailing_citations() -> None:
    text = f"Beitbridge got 42.56% [{A}]. Matobo 45.51%. [{B}]\n- Mbare 0.62 [{M}]"
    parts = sentences(text)
    assert "".join(parts) == text
    assert [p.strip() for p in parts] == [
        f"Beitbridge got 42.56% [{A}].",
        f"Matobo 45.51%. [{B}]",
        f"- Mbare 0.62 [{M}]",
    ]


def test_clauses_bind_text_to_the_next_citation_and_the_tail_to_the_last() -> None:
    parts = clauses(f"Beitbridge 42.56% [{A}][{B}], Mbare 0.62 [{M}] for 54 months.")
    assert [ids for _, ids in parts] == [(A, B), (M,), (M,)]


def test_numbers_skip_identifiers_and_read_seasons_as_years() -> None:
    assert numbers(f"ZW1601 [{A}] in 2026/27: 6.9 million, 41%") == [
        ("2026", 2026.0),
        ("6.9 million", 6.9e6),
        ("41%", 41.0),
    ]


# ---------- binding ----------
@pytest.mark.parametrize(
    "text",
    [
        f"Beitbridge received 42.56% of average [{A}], Matobo 45.51% [{B}].",
        f"Beitbridge and Matobo received 42.56% and 45.51% [{A}][{B}].",
        f"In the 2026/27 season Beitbridge received 42.6% of average [{A}].",
        f"Rain to 20 November 2026 in Beitbridge was 42.56% [{A}].",
        f"Mbare's reading [{M}] is from April 2022, 54 months behind the newest market.",
        f"Retail maize grain cost 0.45 USD/kg in Mbare [{P}].",
    ],
)
def test_bound_claims_pass(text: str) -> None:
    assert problems(text) == []


def test_a_true_number_cited_with_the_wrong_figure_is_caught() -> None:
    assert problems(f"Beitbridge received 45.51% of average [{A}].") == [
        f"45.51% is the value of {B}, not of {A} which it is cited with"
    ]


def test_a_figure_cited_for_the_wrong_place_is_caught() -> None:
    assert problems(f"Matobo received 42.56% of average [{A}].") == [
        f"names matobo but {A} is about beitbridge"
    ]


def test_a_district_figure_is_also_about_its_country() -> None:
    seen = {
        A: {**SEEN[A], "country": "ZW"},
        B: {**SEEN[B], "country": "MW", "place": "Balaka", "pcode": "MW312"},
    }
    ok = f"In Zimbabwe, Beitbridge received 42.56% of average [{A}]."
    assert build_ledger(ok, seen, "", AS_OF).problems() == []
    wrong = f"In Zimbabwe, Balaka received 45.51% of average [{B}]."
    assert build_ledger(wrong, seen, "", AS_OF).problems() == [
        f"names zimbabwe but {B} is about balaka, malawi"
    ]


def test_text_after_the_last_citation_is_bound_to_it() -> None:
    found = problems(f"Beitbridge received 42.56% [{A}], while Matobo got 45.51%.")
    assert f"45.51% is the value of {B}, not of {A} which it is cited with" in found
    assert f"names matobo but {A} is about beitbridge" in found


def test_a_year_outside_the_figures_period_is_caught() -> None:
    assert problems(f"In 2025 Beitbridge received 42.56% [{A}].") == [
        f"states 2025, outside the period of {A} (2026-10-01 to 2026-11-20)"
    ]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (f"Mbare's warning is 0.62% [{M}].", "is stated as a percentage"),
        (f"Maize cost 0.45 ZWG/kg in Mbare [{P}].", "is stated in ZWG"),
        (f"Mbare maize rose 12% [{P}].", "states numbers no tool returned: 12%"),
        ("About 2.5 million people need help.", "states numbers no tool returned"),
        (f"Beitbridge got 45.51% [{PSG}].", f"not of {PSG}"),
    ],
)
def test_units_and_unbound_numbers(text: str, problem: str) -> None:
    assert any(problem in p for p in problems(text)), problems(text)


def test_question_numbers_may_be_repeated_anywhere() -> None:
    text = f"Beitbridge is below 50% at 42.56% [{A}]."
    assert problems(text, "Which districts are below 50%?") == []
    assert problems(text) != []


# ---------- passages ----------
def test_passage_numbers_quotes_and_citation_binding() -> None:
    assert problems(f"FEWS NET expected 2.0 to 2.5 million people in Crisis [{PSG}].") == []
    assert any("3.5" in p for p in problems(f"FEWS NET expected 3.5 million [{PSG}]."))
    quoted = f'Beitbridge got 42.56% [{A}]; FEWS NET said "El Niño cuts the harvest".'
    assert problems(quoted) == [
        'quotes a passage not cited in its sentence: "El Niño cuts the harvest"'
    ]
    assert problems(f'FEWS NET said "El Niño cuts the harvest in the south" [{PSG}].') == []


def test_paraphrases_go_to_the_entailer_and_are_unchecked_without_one() -> None:
    text = f"FEWS NET expected the drought to shrink the southern harvest [{PSG}]."
    unchecked = build_ledger(text, SEEN, as_of=AS_OF)
    assert unchecked.ok
    assert [(c.kind, c.checked) for c in unchecked.claims] == [("entailment", False)]

    class Judge:
        def __init__(self, verdicts: list[bool] | None) -> None:
            self.verdicts = verdicts
            self.pairs: list[tuple[str, str]] = []

        def supported(self, pairs: Sequence[tuple[str, str]]) -> list[bool] | None:
            self.pairs = list(pairs)
            return self.verdicts

    yes, no = Judge([True]), Judge([False])
    assert build_ledger(text, SEEN, as_of=AS_OF, entailer=yes).ok
    assert yes.pairs[0][0] == (
        "FEWS NET, Zimbabwe Key Message Update (February 2024): " + SEEN[PSG]["text"]
    )
    assert PSG not in yes.pairs[0][1]
    assert build_ledger(text, SEEN, as_of=AS_OF, entailer=no).problems() == [
        f"{PSG} does not support: FEWS NET expected the drought to shrink the southern harvest"
    ]


class _Refuse:
    """An entailer that supports nothing and records what it was asked."""

    def __init__(self) -> None:
        self.pairs: list[tuple[str, str]] = []

    def supported(self, pairs: Sequence[tuple[str, str]]) -> list[bool] | None:
        self.pairs.extend(pairs)
        return [False] * len(pairs)


def test_a_statement_of_what_maguta_holds_is_not_checked_against_passages() -> None:
    text = (
        "Maguta holds no current data on cholera in Zimbabwe. "
        f"FEWS NET expected the drought to shrink the southern harvest [{PSG}]."
    )
    judge = _Refuse()
    ledger = build_ledger(text, SEEN, as_of=AS_OF, entailer=judge)
    assert len(judge.pairs) == 1
    assert judge.pairs[0][1].startswith("FEWS NET expected the drought")
    assert ledger.failed_sentences() == {1}


@pytest.mark.parametrize(
    "sentence",
    [
        "Maguta holds no health data, but the southern harvest failed completely.",
        "Maguta has no data on cholera; the southern harvest failed completely.",
        "Maguta holds no data for 2023 on the southern harvest failing.",
    ],
)
def test_a_scope_statement_carrying_a_claim_is_still_checked(sentence: str) -> None:
    judge = _Refuse()
    ledger = build_ledger(f"{sentence} Prices rose [{PSG}].", SEEN, as_of=AS_OF, entailer=judge)
    assert 0 in ledger.failed_sentences()


class _Reply:
    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.messages: list[list[dict[str, Any]]] = []

    def complete(self, messages: Sequence[dict[str, Any]], tools: Sequence[Any]) -> ModelTurn:
        self.messages.append(list(messages))
        return ModelTurn(self.contents.pop(0), tokens=7)


@pytest.mark.parametrize(
    ("content", "verdicts"),
    [
        ('{"verdicts": [true, false]}', [True, False]),
        ('```json\n{"verdicts": [true, true]}\n```', [True, True]),
        ("both are supported", None),
        ('{"verdicts": [true]}', None),
        ('{"verdicts": ["yes", "no"]}', None),
    ],
)
def test_chat_entailer_parses_verdicts_or_gives_none(
    content: str, verdicts: list[bool] | None
) -> None:
    model = _Reply(content)
    entailer = ChatEntailer(model)
    assert entailer.supported([("passage one", "claim one"), ("passage two", "claim two")]) == (
        verdicts
    )
    assert entailer.tokens == 7
    assert "<<<passage two>>>" in model.messages[0][1]["content"]
    assert entailer.supported([]) == []


# ---------- freshness ----------
def test_months_and_limits() -> None:
    assert months_between(date(2022, 4, 30), AS_OF) == 54
    assert months_between(date(2027, 1, 31), AS_OF) == 0
    assert max_age("alps.maize") == 3
    assert max_age("worldbank.gdp") == 12
    assert stale_age(SEEN[M], AS_OF) == 54
    assert stale_age(SEEN[P], AS_OF) is None
    assert stale_age({"indicator": "x", "period_end": None}, AS_OF) is None


def test_stale_figures_get_a_caveat_unless_the_sentence_dates_them() -> None:
    ledger = build_ledger(f"Mbare shows a price warning of 0.62 [{M}].", SEEN, as_of=AS_OF)
    assert ledger.ok
    assert ledger.caveats == [
        (0, f"[{M}] refers to April 2022, 54 months before 29 November 2026.")
    ]
    dated = build_ledger(f"Mbare, April 2022, showed 0.62 [{M}].", SEEN, as_of=AS_OF)
    assert dated.caveats == []
    report = build_ledger(f"FEWS NET expected 2.5 million in Crisis [{PSG}].", SEEN, as_of=AS_OF)
    assert report.caveats == [
        (0, f"[{PSG}] is from FEWS NET's February 2024 report, 33 months old.")
    ]


# ---------- policy ----------
def test_policy_passes_repairs_and_refuses() -> None:
    good = f"Beitbridge received 42.56% [{A}]."
    bad = f"Matobo received 42.56% [{A}]."
    stale = f"Mbare shows 0.62 [{M}]."

    passed = decide(good + " " + stale, build_ledger(good + " " + stale, SEEN, as_of=AS_OF))
    assert passed.outcome is Outcome.PASS
    assert passed.text.endswith(
        "Freshness: " + f"[{M}] refers to April 2022, 54 months before 29 November 2026."
    )

    text = f"{good} {bad}"
    repaired = decide(text, build_ledger(text, SEEN, as_of=AS_OF))
    assert repaired.outcome is Outcome.REPAIR
    assert repaired.removed == [bad]
    assert repaired.text == good + "\n\n(1 statement removed: not supported by Maguta's data.)"

    refused = decide(bad, build_ledger(bad, SEEN, as_of=AS_OF))
    assert refused.outcome is Outcome.REFUSE
    assert refused.removed == [bad]


def test_agent_repairs_after_the_second_failure_and_records_it(tmp_path: Any) -> None:
    keep = f"Beitbridge is at phase 3 [{PHASE_ID}]."
    drop = "About 120,000 people are affected."
    agent, _, _ = _agent(BEITBRIDGE, _text(f"{keep} {drop}"), _text(f"{keep} {drop}"))
    answer = agent.answer("Beitbridge?")
    assert answer.verified
    assert answer.outcome == "repair"
    assert answer.text.startswith(keep)
    assert answer.removed == [drop]
    assert answer.cited == (PHASE_ID,)

    payload = json.loads(write_answer_bundle(answer, tmp_path / "a.json").read_text("utf-8"))
    assert payload["outcome"] == "repair"
    assert payload["removed"] == [drop]
    assert any(c["problem"] for c in payload["ledger"]["claims"])
    doc = ProvDocument.deserialize(content=json.dumps(payload["prov"]), format="json")
    verify = next(r for r in doc.get_records() if "verify/" in str(r.identifier))
    attrs = {str(k): v for k, v in verify.attributes}
    assert attrs["maguta:outcome"] == "repair"
    assert attrs["maguta:removed"] == 1


def test_agent_refuses_when_nothing_verifiable_remains() -> None:
    agent, _, _ = _agent(BEITBRIDGE, _text("About 120,000 people."), _text("About 120,000 people."))
    answer = agent.answer("Beitbridge?")
    assert not answer.verified
    assert answer.outcome == "refuse"
    assert answer.text == REFUSAL


def test_a_paragraph_citation_covers_its_uncited_sentences() -> None:
    text = (
        "FEWS NET's February 2024 report covers the southern lean season. "
        f"Between 2.0 and 2.5 million people face Crisis outcomes [{PSG}].\n"
        "Households elsewhere are doing much better than before."
    )
    ledger = build_ledger(text, SEEN, as_of=AS_OF)
    assert ledger.ok, ledger.problems()
    kinds = [(c.sentence, c.kind, c.ids, c.checked) for c in ledger.claims]
    assert (0, "year", (PSG,), True) in kinds
    assert (0, "entailment", (PSG,), False) in kinds  # bound, so judged when an entailer runs
    assert (2, "uncited", (), False) in kinds  # a new paragraph inherits nothing
    assert ledger.caveats == []  # the paragraph states the report's year


def test_an_inherited_citation_still_checks_numbers() -> None:
    text = f"About 3.5 million people face Crisis. FEWS NET says so [{PSG}]."
    assert any("3.5 million" in p for p in problems(text))


def test_snapshot_ids_are_not_citations() -> None:
    found = problems("FEWS NET says households eat one meal a day [snp_30ddeaba79e12397].")
    assert found[0].startswith("cites snp_30ddeaba79e12397: cite a passage_id")


def test_the_better_draft_is_kept_when_the_rewrite_is_worse() -> None:
    keep = f"Beitbridge is at phase 3 [{PHASE_ID}]."
    drop = f"About 120,000 people are affected [{PHASE_ID}]."
    rewrite = "Beitbridge is at phase 3 [snp_30ddeaba79e12397]."
    agent, _, _ = _agent(BEITBRIDGE, _text(f"{keep} {drop}"), _text(rewrite))
    answer = agent.answer("Beitbridge?")
    assert answer.outcome == "repair"
    assert answer.text.startswith(keep)
    assert answer.removed == [drop]


def test_a_quotation_of_several_sentences_is_one_sentence() -> None:
    passage = {**SEEN[PSG], "text": "Prices rose. Households cut meals. Aid was delayed."}
    seen = {**SEEN, PSG: passage}
    text = f'FEWS NET wrote: "Prices rose. Households cut meals. Aid was delayed." [{PSG}]'
    assert len(sentences(text)) == 1
    assert build_ledger(text, seen, as_of=AS_OF).problems() == []


def test_a_query_row_without_a_place_is_not_a_place_mismatch() -> None:
    row = {"output_id": A, "value": 42.56, "unit": "%"}
    assert build_ledger(f"Beitbridge got 42.56% [{A}].", {**SEEN, A: row}, as_of=AS_OF).ok


def test_quotes_may_elide_with_an_ellipsis_in_order() -> None:
    ok = f'FEWS NET wrote "Between 2.0 and 2.5 million people ... face Crisis outcomes" [{PSG}].'
    assert problems(ok) == []
    swapped = f'FEWS NET wrote that "face Crisis outcomes ... Between 2.0 and 2.5 million" [{PSG}].'
    assert any("quotes words no passage contains" in p for p in problems(swapped))


def test_removing_a_cited_sentence_removes_the_sentences_that_borrowed_its_citation() -> None:
    borrowed = "FEWS NET expected 2.0 to 2.5 million people in Crisis."
    bad = f"Matobo received 42.56% [{A}] and Crisis spread [{PSG}]."
    good = f"Beitbridge received 42.56% [{A}]."
    text = f"{borrowed} {bad} {good}"
    ledger = build_ledger(text, SEEN, as_of=AS_OF)
    assert ledger.inherits == {0: 1}
    verdict = decide(text, ledger)
    assert verdict.outcome is Outcome.REPAIR
    assert verdict.removed == [borrowed, bad]
    assert verdict.text.startswith(good)


def test_a_question_year_is_checked_unless_it_is_denied() -> None:
    question = "Why did maize prices in Mbare halve in 2026?"
    claimed = f"Mbare maize prices in 2026 were 0.62 above trend [{M}]."
    assert any("outside the period" in p for p in problems(claimed, question))
    denied = f"Mbare's warning of 0.62 [{M}] gives no sign that prices halved in 2026."
    assert problems(denied, question) == []


def test_computed_figures_lend_no_citation_to_earlier_sentences() -> None:
    text = f"Mbare is 0.62 above trend. Beitbridge received 42.56% [{A}]."
    assert problems(text) == [f"states 0.62 without citing it (it is the value of {M})"]


def test_every_place_a_clause_names_needs_its_own_cited_figure() -> None:
    listed = f"Beitbridge, Matobo and Gwanda had little rain [{A}][{B}]."
    # Gwanda is a place the data knows, but no figure cited here is about it.
    found = build_ledger(listed, SEEN, as_of=AS_OF, places=["Gwanda"]).problems()
    assert found == [f"names gwanda but {A}, {B} is about beitbridge, matobo"]
    # A place no tool returned a figure for is still read as a place.
    other = f"Marondera Urban is at 42.56% [{A}]."
    assert build_ledger(other, SEEN, as_of=AS_OF).ok  # without the gazetteer: unseen
    assert not build_ledger(other, SEEN, as_of=AS_OF, places=["Marondera Urban"]).ok
    # A province names the container, not a district of the same name.
    held = f"In Matobo province, Beitbridge got 42.56% [{A}]."
    assert build_ledger(held, SEEN, as_of=AS_OF, places=["Matobo"]).ok


PROVINCES = ["Mashonaland West province", "Matabeleland South province", "Masvingo province"]
PROVINCES += ["Southern province", "Central province", "Masvingo", "Beitbridge"]


def test_a_named_province_needs_a_cited_figure_inside_it() -> None:
    # Found by the claim audit (multi_hop-012, K on gpt-4.1-mini): a false 'no districts'
    # conclusion about one province shipped, citing a district of another.
    seen = {A: {**SEEN[A], "province": "Matabeleland South"}}
    wrong = f"No district in Mashonaland West province was drier than Beitbridge, 42.56% [{A}]."
    found = build_ledger(wrong, seen, as_of=AS_OF, places=PROVINCES).problems()
    assert found == [f"names mashonaland west but {A} is about matabeleland south"]
    unnamed = f"No district in Mashonaland West was drier than Beitbridge, 42.56% [{A}]."
    assert not build_ledger(unnamed, seen, as_of=AS_OF, places=PROVINCES).ok
    right = f"In Matabeleland South, Beitbridge received 42.56% [{A}]."
    assert build_ledger(right, seen, as_of=AS_OF, places=PROVINCES).ok
    # a province sharing a district's name is read as the province only when written so
    in_masvingo = {A: {**SEEN[A], "province": "Masvingo"}}
    held = f"Beitbridge, in Masvingo province, received 42.56% [{A}]."
    assert build_ledger(held, in_masvingo, as_of=AS_OF, places=PROVINCES).ok
    district = f"Beitbridge received 42.56% [{A}], less than Masvingo."
    found = build_ledger(district, in_masvingo, as_of=AS_OF, places=PROVINCES).problems()
    assert found == [f"names masvingo but {A} is about beitbridge"]  # the district check


def test_malawis_regions_are_named_only_as_regions() -> None:
    seen = {A: {**SEEN[A], "place": "Balaka", "pcode": "MW301", "province": "Southern"}}
    plain = f"Balaka, in central and southern Malawi, received 42.56% [{A}]."
    assert build_ledger(plain, seen, as_of=AS_OF, places=[*PROVINCES, "Balaka"]).ok
    named = f"Balaka in the Central region received 42.56% [{A}]."
    assert not build_ledger(named, seen, as_of=AS_OF, places=[*PROVINCES, "Balaka"]).ok


def test_numbers_in_a_figures_indicator_may_be_stated() -> None:
    bound = {
        "output_id": A,
        "indicator": "forecast.maize_grain_white.h1.lo80",
        "value": 0.2956,
        "unit": "USD/kg",
        "period_start": "2026-11-01",
        "period_end": "2026-11-30",
    }
    text = f"The 80% prediction interval starts at 0.2956 USD/kg [{A}]."
    assert build_ledger(text, {A: bound}, as_of=AS_OF).ok
    assert not build_ledger(
        f"The 90% interval starts at 0.2956 USD/kg [{A}].", {A: bound}, as_of=AS_OF
    ).ok


def test_last_month_must_be_the_figures_calendar_month() -> None:
    # as of 29 November, "last month" is October: a season to date figure is not
    assert problems(f"Last month Beitbridge received 42.56% of average [{A}].") == [
        f"says Last month (October 2026) but {A} covers 01 October 2026 to 20 November 2026"
    ]
    assert problems(f"Maize cost 0.45 USD/kg in Mbare last month [{P}].") == []
    assert problems(f"This month Beitbridge received 42.56% of average [{A}].")
    # dates named instead: nothing to object to
    assert problems(f"From 1 October to 20 November 2026 Beitbridge received 42.56% [{A}].") == []


def test_dates_bounding_a_returned_figures_period_are_traceable() -> None:
    holds = "It holds rainfall per district from 1 October to 20 November 2026."
    assert problems(f"{holds} Beitbridge received 42.56% [{A}].") == []
    other = "It holds rainfall per district from 3 October to 20 November 2026."
    assert any("3" in p for p in problems(f"{other} Beitbridge received 42.56% [{A}]."))
