"""The ablations change only what they claim to: which tools the agent sees, whether a typed input is
accepted, and where a measure's figures come from. Scripted model, no index, no API."""

import json

import pytest
from agent.core import audit
from agent.prompt import system_prompt
from agent.tools import AuditState, Toolset
from contracts import UnitBaseline
from shared import ChatTurn, ScriptedLLMClient, ToolCall

UNIT = UnitBaseline.model_validate(
    {
        "unit_name": "Test oil mill",
        "sector": "edible_oil",
        "cluster": "alwar-oil-mills-cluster",
        "equipment": [
            {
                "name": "Expeller motor",
                "type": "motor",
                "nameplate_kw": 37.0,
                "operating_hours_per_year": 3000.0,
            }
        ],
        "tariffs": [{"utility": "JVVNL", "energy_rate_per_kwh": 7.5}],
    }
)
MOTOR_INPUTS = {
    "rated_kw": 37.0,
    "load_factor_pct": 75.0,
    "baseline_efficiency_pct": 83.0,
    "target_efficiency_pct": 93.6,
    "operating_hours_per_year": 3000.0,
    "energy_rate_per_kwh": 7.5,
}
TYPED = {"load_factor_pct", "baseline_efficiency_pct", "target_efficiency_pct"}
SOURCES = {
    "rated_kw": "unit:equipment[0].nameplate_kw",
    "operating_hours_per_year": "unit:equipment[0].operating_hours_per_year",
    "energy_rate_per_kwh": "unit:tariffs[0].energy_rate_per_kwh",
} | {k: "stated:typical for a rewound motor" for k in TYPED}


def _tools(variant: str | None) -> Toolset:
    return Toolset(
        AuditState(None, web_enabled=False), lambda *a, **k: [], lambda _: None, unit=UNIT, variant=variant
    )


def _names(variant: str | None) -> set[str]:
    return {t["function"]["name"] for t in _tools(variant).specs()}


def _call(tool: str, **arguments) -> ToolCall:
    return ToolCall(id=f"{tool}-{len(json.dumps(arguments))}", name=tool, arguments=arguments)


def test_default_agent_is_unchanged():
    assert {"search_cases", "get_case", "run_calculator", "propose_measure"} <= _names(None)
    assert "propose_stated_measure" not in _names(None)
    assert system_prompt() == system_prompt(variant=None)


def test_no_retrieval_hides_search_and_allows_uncited_indicative():
    tools = _tools("no_retrieval")
    assert not {"search_cases", "get_case"} & _names("no_retrieval")
    assert "search_cases" in json.loads(tools.dispatch("search_cases", {"query": "motor"}))["error"]
    accepted = tools.dispatch(
        "propose_indicative",
        {"title": "x", "family": "vfd", "description": "x", "cited_cases": [], "data_needed": ["flow"]},
    )
    assert json.loads(accepted)["accepted"]
    # The default agent still has to cite a precedent.
    rejected = _tools(None).dispatch(
        "propose_indicative",
        {"title": "x", "family": "vfd", "description": "x", "cited_cases": [], "data_needed": ["flow"]},
    )
    assert "cite at least one" in json.loads(rejected)["error"]


def test_free_inputs_accepts_a_typed_value_the_default_rejects():
    arguments = {"name": "efficient_motor", "inputs": MOTOR_INPUTS, "input_sources": SOURCES}
    assert "unknown source" in json.loads(_tools(None).dispatch("run_calculator", arguments))["error"]
    run = json.loads(_tools("free_inputs").dispatch("run_calculator", arguments))
    assert run["run_id"] == "run1" and run["outputs"]["annual_cost_savings"] > 0


def test_no_calculators_records_the_models_own_figures():
    assert not {"run_calculator", "propose_measure"} & _names("no_calculators")
    turns = [
        ChatTurn(
            tool_calls=[
                _call(
                    "propose_stated_measure",
                    title="IE3 motor",
                    family="efficient_motor",
                    description="Replace the rewound motor.",
                    annual_cost_savings=42000,
                    investment=90000,
                    payback_years=2.1,
                    cited_cases=[],
                )
            ]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
    ]
    report = audit(
        UNIT,
        llm=ScriptedLLMClient(turns),
        search=lambda *a, **k: [],
        get_case=lambda _: None,
        variant="no_calculators",
    )
    [measure] = report.measures
    assert measure.annual_savings_value == 42000 and measure.payback_years == 2.1
    assert measure.calculation is None  # scoring counts this as an unsupported number


def test_unknown_variant_fails_before_any_audit():
    with pytest.raises(ValueError, match="unknown variant"):
        _tools("no_brain")
