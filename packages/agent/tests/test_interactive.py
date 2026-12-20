"""The web app's interactive mode: opt-in only, so the evaluated agent is unchanged by default."""

from agent.core import AuditRun, precedent_range
from agent.prompt import SYSTEM_PROMPT
from agent.tools import TOOL_SPECS, AuditState, Toolset, _coerce_lists
from contracts import CaseChunk, ManualMeasure, SpotReading, UnitBaseline
from shared import ChatTurn, ScriptedLLMClient, ToolCall

UNIT = UnitBaseline.model_validate(
    {
        "unit_name": "Mill",
        "sector": "edible_oil",
        "cluster": "x",
        "equipment": [{"name": "Expeller motor", "type": "motor", "nameplate_kw": 37.0}],
        "tariffs": [{"utility": "JVVNL", "energy_rate_per_kwh": 7.5}],
    }
)
CASE = CaseChunk(chunk_id="m1", text="IE3 motor", source_id="manual-1", source_type="manual", cluster="y", technology="efficient_motor")  # fmt: skip  # noqa: E501
MANUAL = ManualMeasure.model_construct(
    measure_id="manual-1", annual_savings_inr=120000.0, annual_savings_inr_max=340000.0, payback_years=0.8,
    payback_years_max=2.0, investment_inr=None, investment_inr_max=None, annual_energy_savings_value=None,
)  # fmt: skip


def _call(name, **arguments):
    return ToolCall(id=name, name=name, arguments=arguments)


def _run(turns, **kwargs):
    return AuditRun(
        UNIT,
        llm=ScriptedLLMClient(turns),
        search=lambda *a, **k: [CASE],
        get_case=lambda _: MANUAL,
        answerer=lambda questions: [],
        **kwargs,
    )


def test_defaults_are_the_evaluated_agent():
    run = _run([])
    assert run.messages[0]["content"] == SYSTEM_PROMPT
    assert run.tools.specs() == [t for t in TOOL_SPECS if t["function"]["name"] != "research_web"]


def test_interactive_adds_tiers_equipment_and_withdraw():
    names = {t["function"]["name"]: t for t in _run([], interactive=True).tools.specs()}
    assert "withdraw_measure" in names
    assert "equipment" in names["propose_measure"]["function"]["parameters"]["properties"]
    question = names["ask_user"]["function"]["parameters"]["properties"]["questions"]["items"]
    assert question["properties"]["tier"]["enum"] == ["critical", "helpful"]


def test_tier_is_required_in_interactive_mode():
    tools = Toolset(
        AuditState(None, False), lambda *a, **k: [], lambda _: None, None, UNIT, lambda q: [], True
    )
    assert "error" in tools.dispatch("ask_user", {"questions": ["hours?"]})
    assert "error" not in tools.dispatch(
        "ask_user", {"questions": [{"question": "hours?", "tier": "critical"}]}
    )


def test_precedent_range_comes_from_the_cases_own_figures():
    r = precedent_range(["manual-1", "web:1"], lambda _: MANUAL)
    assert (r.annual_savings_min, r.annual_savings_max) == (120000.0, 340000.0)
    assert (r.payback_years_min, r.payback_years_max) == (0.8, 2.0)


def test_revise_withdraws_a_rejected_measure_and_records_new_data():
    turns = [
        ChatTurn(tool_calls=[_call("search_cases", query="IE3 motor")]),
        ChatTurn(
            tool_calls=[
                _call(
                    "propose_indicative",
                    title="IE3 motor",
                    family="efficient_motor",
                    description="Replace it.",
                    cited_cases=["manual-1"],
                    data_needed=["hours"],
                    equipment="Expeller motor",
                )  # fmt: skip
            ]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
        # The revision: the owner rejects the measure.
        ChatTurn(
            tool_calls=[_call("withdraw_measure", title="IE3 motor", reason="owner replaced it last year")]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
    ]
    events = []
    run = _run(turns, interactive=True, on_event=events.append)
    first = run.run()
    (measure,) = first.measures
    assert measure.equipment == "Expeller motor"
    assert measure.precedent_range.payback_years_max == 2.0
    revised = run.revise("We replaced that motor last year. It runs 6000 h/yr.", [SpotReading(parameter="hours", value=6000, unit="h/yr")])  # fmt: skip  # noqa: E501
    assert revised.measures == []
    assert run.tools.unit.spot_readings[-1].value == 6000
    revision = [m for m in run.messages if m["role"] == "user"][-1]["content"]
    assert "unit:spot_readings[0].value = 6000" in revision
    assert {"type": "withdrawn", "title": "IE3 motor"} in events


def test_web_app_asks_the_owner_only_once():
    def toolset(max_rounds):
        state = AuditState(None, False)
        return Toolset(state, lambda *a, **k: [], lambda _: None, None, UNIT, lambda q: [], True, max_rounds)

    ask = {
        "questions": [
            {"question": "hours?", "tier": "critical", "hint": "on the log", "example": "6,000 h/yr"}
        ]
    }
    once = toolset(1)
    assert "error" not in once.dispatch("ask_user", ask)
    assert "already asked the owner once" in once.dispatch("ask_user", ask)
    unlimited = toolset(None)  # the default, which evaluation's ask mode uses
    assert all("error" not in unlimited.dispatch("ask_user", ask) for _ in range(3))


def test_a_malformed_source_is_a_tool_error_not_a_crash():
    tools = Toolset(AuditState(None, False), lambda *a, **k: [], lambda _: None, None, UNIT)
    result = tools.dispatch(
        "run_calculator",
        {
            "name": "bill_based_checks",
            "inputs": {"check_type": "power_factor", "billing_data": {"annual_eligible_charge": 1}},
            "input_sources": {
                "check_type": "constant:x",
                "billing_data": {"annual_eligible_charge": "derived:1"},
            },
        },
    )
    assert "error" in result


def test_a_list_sent_as_a_json_string_is_decoded_and_a_plain_string_is_a_tool_error():
    # Seen live: missing_inputs arrived as '["..."]', was stored as a string and crashed the report build.
    tools = Toolset(AuditState(None, False), lambda *a, **k: [], lambda _: None, None, UNIT)
    fixed, bad = _coerce_lists(tools._tool_propose_measure, {"missing_inputs": '["hours", "tariff"]'})
    assert fixed["missing_inputs"] == ["hours", "tariff"] and bad == []
    args = {
        "title": "VFD",
        "family": "vfd",
        "description": "d",
        "cited_cases": ["x"],
        "data_needed": "load profile",
    }
    result = tools.dispatch("propose_indicative", args)
    assert "data_needed must be a JSON array" in result
    assert tools.state.proposals == []


def _finance_life(interactive):
    unit = UNIT.model_copy(
        update={"spot_readings": [SpotReading(parameter="Project life", value=10, unit="years")]}
    )
    tools = Toolset(
        AuditState(None, False), lambda *a, **k: [], lambda _: None, None, unit, None, interactive
    )
    inputs = {"investment": 1, "annual_savings": 1, "project_life_years": 8, "discount_rate_pct": 10}
    sources = {
        "investment": "derived:{unit:equipment[0].nameplate_kw} * 1000",
        "annual_savings": "derived:{unit:equipment[0].nameplate_kw} * 1000",
        "project_life_years": "constant:project_life_years",
        "discount_rate_pct": "constant:discount_rate_pct",
    }
    reply = tools.dispatch(
        "run_calculator", {"name": "finance_metrics", "inputs": inputs, "input_sources": sources}
    )
    assert "error" not in reply, reply
    result, used = tools.state.runs["run1"]
    return result.inputs["project_life_years"], used["project_life_years"]


def test_the_owners_project_life_replaces_the_standard_one():
    assert _finance_life(interactive=True) == (10, "unit:spot_readings[0].value")
    assert _finance_life(interactive=False) == (8, "constant:project_life_years")
