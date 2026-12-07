"""Lookup agent: tool use over the MCP server, verification of every figure, answer bundles.

The chat model is scripted (a fake that returns planned turns), so these tests need no
network and no Neo4j; the MCP server is the real one, over a lookups stub. A ``live``
test runs one question against the configured Azure OpenAI deployment.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest
from mcp.types import CallToolResult
from prov.model import ProvDocument
from typer.testing import CliRunner

from maguta import cli
from maguta.agent import lookup
from maguta.agent.azure import AzureChat, ModelNotConfiguredError, credential
from maguta.agent.lookup import (
    REFUSAL,
    LookupAgent,
    ModelTurn,
    ToolCallRecord,
    check_answer,
    openai_tools,
)
from maguta.config import Settings, get_settings
from maguta.provenance.answer import ANSWER_FORMAT, answer_id, write_answer_bundle
from maguta.tools.lookups import Lookups
from maguta.tools.server import build_server

PHASE_ID = "res_8124693ef35a5faa"
EXPOSURE_ID = "res_898a09235862da59"
PHASE: dict[str, Any] = {
    "output_id": PHASE_ID,
    "indicator": "fews_net.max_zone_phase.cs",
    "value": 3.0,
    "unit": "IPC compatible phase",
    "period_start": "2026-10-01",
    "period_end": "2027-01-31",
    "pcode": "ZW1601",
    "place": "Beitbridge",
    "bundles": ["data/bundles/run_1.json"],
    "sources": [{"source_id": "fewsnet_ipc_zwe", "url": "https://fdw.fews.net/api/x?y=2019"}],
}
EXPOSURE: dict[str, Any] = {
    "output_id": EXPOSURE_ID,
    "indicator": "population.in_districts_with_phase3plus_zone.cs",
    "value": 6956355.0,
    "unit": "people",
    "period_start": "2026-10-01",
    "period_end": "2027-01-31",
    "pcode": "ZW",
    "place": "Zimbabwe",
    "bundles": ["data/bundles/run_1.json"],
    "sources": [],
}
PEW: dict[str, Any] = {
    **PHASE,
    "output_id": "res_ac6257e749f02472",
    "indicator": "alps.maize",
    "value": 0.6194,
}


class StubLookups(Lookups):
    """The real tool server over canned graph answers."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    def find_place(self, name: str) -> list[dict[str, Any]]:
        self.calls.append(("find_place", name))
        return [{"kind": "district", "id": "ZW1601", "name": "Beitbridge"}]

    def figures(self, pcode: str, indicator: str | None = None) -> list[dict[str, Any]]:
        self.calls.append(("figures", (pcode, indicator)))
        held: dict[str, list[dict[str, Any]]] = {"ZW1601": [PHASE, PEW], "ZW": [EXPOSURE]}
        return [
            f
            for f in held.get(pcode, [])
            if indicator is None or str(f["indicator"]).startswith(indicator)
        ]

    def place_names(self) -> list[str]:
        return ["Beitbridge", "Zimbabwe"]

    def indicators(self, pcode: str | None = None) -> list[str]:
        return ["fews_net.max_zone_phase.cs"]


class ScriptedModel:
    name = "scripted"

    def __init__(self, turns: Sequence[ModelTurn]) -> None:
        self._turns = list(turns)
        self.seen: list[list[dict[str, Any]]] = []

    def complete(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> ModelTurn:
        self.seen.append(list(messages))
        return self._turns.pop(0)


def _tool(name: str, arguments: dict[str, Any], call_id: str = "c1") -> ModelTurn:
    return ModelTurn(None, (ToolCallRecord(call_id, name, json.dumps(arguments)),), tokens=10)


def _text(content: str) -> ModelTurn:
    return ModelTurn(content, tokens=5)


def _agent(*turns: ModelTurn) -> tuple[LookupAgent, ScriptedModel, StubLookups]:
    stub = StubLookups()
    model = ScriptedModel(turns)
    return LookupAgent(build_server(stub), model), model, stub


BEITBRIDGE = _tool("get_figures", {"pcode": "ZW1601", "indicator": "fews_net."})


# ---------- the loop ----------
def test_tools_are_the_mcp_servers_tools() -> None:
    tools = openai_tools(build_server(StubLookups()))
    names = {t["function"]["name"] for t in tools}
    assert names == {
        "find_place",
        "get_figures",
        "price_alerts",
        "market_prices",
        "forecast_price",
        "districts_at_phase",
        "graph_query",
    }
    figures = next(t for t in tools if t["function"]["name"] == "get_figures")
    assert "pcode" in figures["function"]["parameters"]["properties"]


def test_verified_answer_cites_tool_figures() -> None:
    agent, model, stub = _agent(
        _tool("find_place", {"name": "Beitbridge"}),
        BEITBRIDGE,
        _text(f"Beitbridge is at phase 3 for October 2026 to January 2027 [{PHASE_ID}]."),
    )
    answer = agent.answer("Food insecurity in Beitbridge?")
    assert answer.verified
    assert answer.cited == (PHASE_ID,)
    assert answer.figures[PHASE_ID]["place"] == "Beitbridge"
    assert [u.name for u in answer.tool_uses] == ["find_place", "get_figures"]
    assert answer.tool_uses[1].output_ids == (PHASE_ID,)
    assert answer.tokens == 25
    assert stub.calls[1] == ("figures", ("ZW1601", "fews_net."))
    tool_messages = [m for m in model.seen[-1] if m["role"] == "tool"]
    assert PHASE_ID in tool_messages[-1]["content"]


def test_an_invented_figure_is_sent_back_then_fixed() -> None:
    agent, model, _ = _agent(
        BEITBRIDGE,
        _text(f"Beitbridge is at phase 3 [{PHASE_ID}], with 120,000 people affected."),
        _text(f"Beitbridge is at phase 3 [{PHASE_ID}]."),
    )
    answer = agent.answer("Beitbridge?")
    assert answer.verified
    assert "120,000" in answer.problems[0]
    feedback = model.seen[-1][-1]
    assert feedback["role"] == "user"
    assert "failed verification" in feedback["content"]


def test_a_second_failure_is_a_refusal() -> None:
    agent, _, _ = _agent(
        BEITBRIDGE,
        _text("Beitbridge is at phase 3 [res_0000000000000000]."),
        _text("Beitbridge is at phase 3 [res_0000000000000000]."),
    )
    answer = agent.answer("Beitbridge?")
    assert not answer.verified
    assert answer.text == REFUSAL
    assert "cites ids no tool returned: res_0000000000000000" in answer.problems[0]


def test_no_data_answers_pass_without_citations() -> None:
    agent, _, _ = _agent(
        _tool("get_figures", {"pcode": "ZW9999"}),
        _text("Maguta holds no figures for that place."),
    )
    answer = agent.answer("Lusaka?")
    assert answer.verified
    assert answer.cited == ()


def test_empty_filters_list_available_indicators() -> None:
    agent, model, _ = _agent(
        _tool("get_figures", {"pcode": "ZW1601", "indicator": "fews_net.max_zone_phase.current"}),
        _text("No figures."),
    )
    agent.answer("Beitbridge phase?")
    reply = json.loads(model.seen[-1][-1]["content"])
    assert reply == {"figures": [], "available_indicators": ["fews_net.max_zone_phase.cs"]}


def test_tool_budget_and_bad_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lookup, "MAX_TOOL_CALLS", 2)
    calls = tuple(
        ToolCallRecord(f"c{i}", "find_place", json.dumps({"name": "x"})) for i in range(3)
    )
    agent, model, stub = _agent(
        ModelTurn(None, (ToolCallRecord("bad", "find_place", "{not json"),)),
        ModelTurn(None, calls),
        _text("No figures."),
    )
    agent.answer("?")
    replies = [m["content"] for m in model.seen[-1] if m["role"] == "tool"]
    assert "not valid JSON" in replies[0]
    assert "tool budget of 2 calls used" in replies[-1]
    assert len(stub.calls) == 2  # bad JSON never reached the tool; budget stopped the third


# ---------- the deterministic check ----------
SEEN: dict[str, dict[str, Any]] = {
    PHASE_ID: PHASE,
    EXPOSURE_ID: EXPOSURE,
    str(PEW["output_id"]): PEW,
}


@pytest.mark.parametrize(
    "text",
    [
        f"6,956,355 people [{EXPOSURE_ID}].",
        f"About 6.96 million people [{EXPOSURE_ID}].",
        f"About 7 million people [{EXPOSURE_ID}].",
        f"PEW 0.62 [{PEW['output_id']}] in October 2026.",
        f"Phase 3 in Beitbridge (ZW1601) from 1 October 2026 [{PHASE_ID}].",
    ],
)
def test_check_accepts_returned_figures_and_roundings(text: str) -> None:
    assert check_answer(text, SEEN) == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (f"PEW 2 [{PEW['output_id']}].", "states numbers no tool returned: 2"),
        (f"6.9 million people [{EXPOSURE_ID}].", "6.9 million"),
        (f"41% of the population [{EXPOSURE_ID}].", "41%"),
        ("Beitbridge has 6,956,355 people.", "without citing it"),
        ("The fetch URL year 2019 [res_0000000000000000].", "cites ids no tool returned"),
    ],
)
def test_check_refuses_new_numbers(text: str, problem: str) -> None:
    assert any(problem in p for p in check_answer(text, SEEN))


def test_a_year_must_lie_in_the_cited_figures_period() -> None:
    # 2019 appears in a source URL of the figure, but the figure is about 2026 to 2027.
    problems = check_answer(f"In 2019 phase 3 [{PHASE_ID}].", SEEN)
    assert problems == [f"states 2019, outside the period of {PHASE_ID} (2026-10-01 to 2027-01-31)"]


# ---------- answer bundle ----------
def test_answer_bundle_is_w3c_prov_linking_figures(tmp_path: Any) -> None:
    agent, _, _ = _agent(BEITBRIDGE, _text(f"Phase 3 [{PHASE_ID}]."))
    answer = agent.answer("Beitbridge?")
    path = write_answer_bundle(answer, tmp_path / "a.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["format"] == ANSWER_FORMAT
    assert payload["answer_id"] == answer_id(answer)
    assert payload["cited"] == [PHASE_ID]
    doc = ProvDocument.deserialize(content=json.dumps(payload["prov"]), format="json")
    kinds = {type(r).__name__ for r in doc.get_records()}
    assert {
        "ProvActivity",
        "ProvAgent",
        "ProvDerivation",
        "ProvUsage",
        "ProvCommunication",
    } <= kinds
    result = payload["prov"]["entity"][f"maguta:{PHASE_ID}"]
    assert result["maguta:bundle"] == "data/bundles/run_1.json"


# ---------- Azure model ----------
def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_azure_needs_configuration() -> None:
    with pytest.raises(ModelNotConfiguredError, match="MAGUTA_AZURE_OPENAI_ENDPOINT"):
        AzureChat(_settings())


def test_azure_sends_tools_and_reads_tool_calls() -> None:
    settings = _settings(
        azure_openai_endpoint="https://example.openai.azure.com/",
        azure_openai_api_key="test-key",
        azure_openai_chat_deployment="chat-mini",
    )
    completion = {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "gpt-4.1-mini",
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "find_place", "arguments": '{"name":"Gwanda"}'},
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json=completion)

    model = AzureChat(settings, transport=httpx2.MockTransport(handler))
    turn = model.complete([{"role": "user", "content": "q"}], [{"type": "function"}])
    assert str(requests[0].url) == "https://example.openai.azure.com/openai/v1/chat/completions"
    sent = json.loads(requests[0].content)
    assert sent["model"] == "chat-mini"
    assert sent["tools"] == [{"type": "function"}]
    assert sent["temperature"] == 0.0
    assert turn.tool_calls == (ToolCallRecord("call_1", "find_place", '{"name":"Gwanda"}'),)
    assert turn.tokens == 120


def test_reasoning_deployments_fall_back_to_default_temperature_and_responses() -> None:
    settings = Settings(
        _env_file=None,
        azure_openai_endpoint="https://example.openai.azure.com/",
        azure_openai_api_key="test-key",
        azure_openai_chat_deployment="chat-miniv2",
    )
    requests: list[dict[str, Any]] = []
    response = {
        "id": "r",
        "object": "response",
        "created_at": 0,
        "model": "gpt-6-sol",
        "status": "completed",
        "output": [
            {
                "type": "function_call",
                "id": "fc_1",
                "call_id": "call_1",
                "name": "find_place",
                "arguments": '{"name":"Gwanda"}',
                "status": "completed",
            },
            {
                "type": "message",
                "id": "m_1",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": "Looking.", "annotations": []}],
            },
        ],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 50,
            "output_tokens": 10,
            "total_tokens": 60,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 4},
        },
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        requests.append({"path": request.url.path, **body})
        if "temperature" in body:
            message = "Unsupported value: 'temperature' does not support 0.0 with this model."
            return httpx2.Response(400, json={"error": {"message": message}})
        if request.url.path.endswith("chat/completions") and body.get("tools"):
            message = "Function tools with reasoning_effort are not supported; use /v1/responses"
            return httpx2.Response(400, json={"error": {"message": message}})
        return httpx2.Response(200, json=response)

    model = AzureChat(settings, transport=httpx2.MockTransport(handler))
    tools = [{"type": "function", "function": {"name": "find_place", "parameters": {}}}]
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": "q"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "call_0", "type": "function", "function": {"name": "f", "arguments": "{}"}}
            ],
        },
        {"role": "tool", "tool_call_id": "call_0", "content": "{}"},
    ]
    turn = model.complete(messages, tools)
    assert (model.api, model.temperature_note.startswith("default")) == ("responses", True)
    assert turn.tool_calls == (ToolCallRecord("call_1", "find_place", '{"name":"Gwanda"}'),)
    assert (turn.content, turn.tokens) == ("Looking.", 60)
    sent = requests[-1]
    assert sent["path"].endswith("/responses")
    assert sent["tools"][0]["name"] == "find_place"
    assert [i.get("type", i.get("role")) for i in sent["input"]] == [
        "user",
        "function_call",
        "function_call_output",
    ]


# ---------- CLI ----------
def test_cli_ask_prints_answer_and_writes_bundle(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    @contextmanager
    def no_driver() -> Iterator[None]:
        yield None

    model = ScriptedModel([BEITBRIDGE, _text(f"Phase 3 [{PHASE_ID}].")])
    monkeypatch.setattr(cli, "AzureChat", lambda _settings: model)
    monkeypatch.setattr(cli, "_driver", no_driver)
    monkeypatch.setattr(cli, "Lookups", lambda *_: StubLookups())
    get_settings.cache_clear()
    out = CliRunner().invoke(cli.app, ["ask", "Beitbridge?", "--bundle", str(tmp_path / "a.json")])
    assert out.exit_code == 0, out.output
    assert PHASE_ID in out.output
    assert "verified; 1 cited; 1/1 claims checked" in out.output
    assert (tmp_path / "a.json").exists()

    refusing = ScriptedModel([_text("120 people."), _text("120 people.")])
    monkeypatch.setattr(cli, "AzureChat", lambda _settings: refusing)
    out = CliRunner().invoke(cli.app, ["ask", "?"])
    assert out.exit_code == 1
    assert "refused" in out.output


def test_cli_ask_without_model_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_settings: Settings) -> AzureChat:
        raise ModelNotConfiguredError("set MAGUTA_AZURE_OPENAI_ENDPOINT")

    monkeypatch.setattr(cli, "AzureChat", missing)
    out = CliRunner().invoke(cli.app, ["ask", "?"])
    assert out.exit_code == 1
    assert "MAGUTA_AZURE_OPENAI_ENDPOINT" in out.output


@pytest.mark.live
def test_live_azure_model_answers_from_tools() -> None:
    settings = Settings(_env_file=Path(__file__).parents[1] / ".env")  # tests run hermetic
    if not settings.azure_openai_endpoint:
        pytest.skip("no Azure OpenAI deployment configured")
    agent = LookupAgent(build_server(StubLookups()), AzureChat(settings))
    answer = agent.answer("What is the food insecurity phase in Beitbridge?")
    assert answer.verified, answer.problems
    assert PHASE_ID in answer.cited


def test_credential_is_the_key_or_an_entra_token_provider() -> None:
    keyed = Settings(_env_file=None, azure_openai_api_key="k")
    assert credential(keyed) == "k"
    assert credential(Settings(_env_file=None)) is None
    identity = Settings(_env_file=None, azure_openai_use_identity=True)
    assert callable(credential(identity))  # tokens are fetched on the first call only


def test_embeddings_can_use_their_own_endpoint_and_key() -> None:
    from maguta.agent.azure import AzureEmbedder  # noqa: PLC0415

    settings = Settings(
        _env_file=None,
        azure_openai_endpoint="https://chat.example.com/",
        azure_openai_use_identity=True,
        azure_openai_embedding_endpoint="https://embed.example.com/",
        azure_openai_embedding_api_key="embed-key",
        azure_openai_embedding_deployment="embed-large",
    )
    embedder = AzureEmbedder(settings)
    assert str(embedder._client.base_url) == "https://embed.example.com/openai/v1/"
    assert embedder._client.api_key == "embed-key"


def test_an_empty_reply_is_asked_again_then_refused() -> None:
    agent, model, _ = _agent(BEITBRIDGE, _text(""), _text(f"Phase 3 [{PHASE_ID}]."))
    answer = agent.answer("Beitbridge?")
    assert answer.verified
    assert answer.cited == (PHASE_ID,)
    assert "reply was empty" in model.seen[-1][-1]["content"]
    agent, _, _ = _agent(BEITBRIDGE, _text(""), _text("   "))
    refused = agent.answer("Beitbridge?")
    assert not refused.verified
    assert refused.text == REFUSAL
    assert refused.problems == ["the model returned no answer"]


def test_a_content_filter_block_becomes_a_refusal_that_says_why() -> None:
    settings = _settings(
        azure_openai_endpoint="https://example.openai.azure.com/",
        azure_openai_api_key="test-key",
        azure_openai_chat_deployment="gpt-oss-120b",
    )
    # the body Azure returned for trap-024 (a false premise question) on gpt-oss-120b
    blocked = {
        "id": "x",
        "object": "chat.completion",
        "model": "",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": ""},
                "finish_reason": "content_filter",
                "content_filter_results": {
                    "error": {
                        "code": "content_filter",
                        "message": "Response content blocked by label 'Jailbreak'.",
                    }
                },
            }
        ],
        "usage": {"prompt_tokens": 2421, "total_tokens": 2421},
    }
    model = AzureChat(
        settings, transport=httpx2.MockTransport(lambda _: httpx2.Response(400, json=blocked))
    )
    turn = model.complete([{"role": "user", "content": "q"}], [])
    assert turn.blocked == "Response content blocked by label 'Jailbreak'."
    agent, _, _ = _agent(BEITBRIDGE, ModelTurn(None, blocked=turn.blocked))
    refused = agent.answer("Why did prices halve?")
    assert refused.text == REFUSAL
    assert not refused.verified
    assert refused.problems == [
        "the provider's content filter blocked the reply: "
        "Response content blocked by label 'Jailbreak'."
    ]
    other = httpx2.Response(400, json={"error": {"code": "bad", "message": "no"}})
    with pytest.raises(Exception, match="400"):
        AzureChat(settings, transport=httpx2.MockTransport(lambda _: other)).complete([], [])


# ---------- scope statements ----------
@pytest.mark.parametrize(
    ("question", "note"),
    [
        ("What is the cholera situation in Malawi?", "Maguta holds no health data of its own."),
        ("Malnutrition rates in Binga?", "Maguta holds no nutrition data of its own."),
        (
            "Has conflict or malaria worsened hunger?",
            "Maguta holds no health or conflict data of its own.",
        ),
        ("Which districts face food insecurity?", None),
        ("What is the maize price in Mzuzu?", None),
    ],
)
def test_scope_note_names_what_maguta_does_not_hold(question: str, note: str | None) -> None:
    assert lookup.scope_note(question) == note


def test_an_out_of_scope_answer_opens_with_its_scope_written_by_code() -> None:
    sourced = lookup.Answer(
        question="Cholera in Malawi?",
        text="FEWS NET reported X [psg_1].",
        verified=True,
        cited=("psg_1",),
    )
    assert lookup.with_scope(sourced).text.startswith(
        "Maguta holds no health data of its own. What follows is from published reports."
    )
    refused = lookup.Answer(question="Cholera now?", text=REFUSAL, verified=False, cited=())
    assert lookup.with_scope(refused).text == (
        "Maguta holds no health data of its own. Nothing in the reports Maguta holds on it could "
        "be verified either."
    )
    said = lookup.Answer(
        question="Cholera now?",
        text="Maguta holds no direct data on cholera. FEWS NET reported X [psg_1].",
        verified=True,
        cited=("psg_1",),
    )
    assert lookup.with_scope(said).text == (  # the model's weaker sentence gives way
        "Maguta holds no health data of its own. "
        "What follows is from published reports."
        "\n\nFEWS NET reported X [psg_1]."
    )
    again = lookup.with_scope(said).text
    assert again.count("Maguta holds no") == 1  # never twice


def test_a_replaced_scope_sentence_leaves_no_dangling_connective() -> None:
    said = lookup.Answer(
        question="Cholera in Malawi?",
        text="Maguta holds no direct data on cholera. However, FEWS NET reported X [psg_1].",
        verified=True,
        cited=("psg_1",),
    )
    assert lookup.with_scope(said).text.endswith("\n\nFEWS NET reported X [psg_1].")


def test_an_out_of_scope_answer_citing_nothing_says_nothing_follows() -> None:
    # the model offered to search instead of searching: no report follows the note
    offered = lookup.Answer(
        question="Cholera in Zimbabwe?",
        text="It has no current data on cholera. Would you like me to search reports?",
        verified=True,
        cited=(),
    )
    assert lookup.with_scope(offered).text == (
        "Maguta holds no health data of its own. Nothing in the reports Maguta holds on it "
        "could be verified either."
    )


def test_a_national_question_on_a_district_indicator_gets_the_districts() -> None:
    class Rainfall(StubLookups):
        def in_districts(self, country: str, indicator: str) -> list[dict[str, Any]]:
            self.calls.append(("in_districts", (country, indicator)))
            return [PHASE]

    result = asyncio.run(
        build_server(Rainfall()).call_tool(
            "get_figures", {"pcode": "ZW", "indicator": "fews_net.max_zone_phase.cs"}
        )
    )
    assert isinstance(result, CallToolResult)
    reply = json.dumps(result.structured_content)
    assert "held per district" in reply
    assert PHASE["output_id"] in reply
