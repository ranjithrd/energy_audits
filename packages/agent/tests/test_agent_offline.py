"""End-to-end agent runs with a scripted model and a BM25-only index over the real handover data:
no API calls, no embedding model. Each test plays the model's turns and checks what the loop and the
tool guards do with them."""

import json
from functools import cache

import pytest
from agent.core import audit
from agent.tools import AuditState, Toolset
from agent.web import ScriptedSearch, SearchHit, WebResearcher
from contracts import DPRRecord, ManualMeasure, UnitBaseline
from retrieval import Index, get_case
from retrieval.cases import HANDOVER
from retrieval.chunking import chunk_dpr, chunk_manual
from shared import ChatTurn, ScriptedLLMClient, ToolCall, read_jsonl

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
        "spot_readings": [
            {"parameter": "motor load", "value": 75.0, "unit": "%"},
            {"parameter": "motor efficiency", "value": 83.0, "unit": "%"},
            {"parameter": "quoted IE3 efficiency", "value": 93.6, "unit": "%"},
        ],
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
# Every motor input sourced from the unit, so a test can swap one source for the case it is checking.
MOTOR_SOURCES = {
    "rated_kw": "unit:equipment[0].nameplate_kw",
    "load_factor_pct": "unit:spot_readings[0].value",
    "baseline_efficiency_pct": "unit:spot_readings[1].value",
    "target_efficiency_pct": "unit:spot_readings[2].value",
    "operating_hours_per_year": "unit:equipment[0].operating_hours_per_year",
    "energy_rate_per_kwh": "unit:tariffs[0].energy_rate_per_kwh",
}


@cache
def _index() -> Index:
    chunks = [c for r in read_jsonl(HANDOVER / "dpr_records.jsonl", DPRRecord) for c in chunk_dpr(r)]
    chunks += [
        c for m in read_jsonl(HANDOVER / "manual_measures.jsonl", ManualMeasure) for c in chunk_manual(m)
    ]
    return Index.build(chunks, embed=False)


def _call(tool: str, **arguments) -> ToolCall:
    return ToolCall(id=f"{tool}-{len(json.dumps(arguments))}", name=tool, arguments=arguments)


def _run(turns: list[ChatTurn], exclude: str | None = "alwar-oil-mills-cluster", researcher=None):
    llm = ScriptedLLMClient(turns)
    report = audit(
        UNIT,
        exclude_cluster=exclude,
        llm=llm,
        researcher=researcher,
        search=_index().search,
        get_case=get_case,
    )
    return report, llm


def _first_motor_case() -> str:
    return _index().search("energy efficient motor", exclude_cluster="alwar-oil-mills-cluster")[0].source_id


def _case_percentages(case_id: str) -> list[float]:
    return [i.value for i in get_case(case_id).inputs if i.unit.strip() == "%" and 0 < i.value <= 100]


def _motor_audit_turns(case_id: str) -> list[ChatTurn]:
    load, base, target = (sorted(_case_percentages(case_id)) * 3)[:3]
    inputs = MOTOR_INPUTS | {"load_factor_pct": load, "baseline_efficiency_pct": min(base, target)}
    inputs |= {"target_efficiency_pct": max(base, target) + (1e-9 if base == target else 0)}
    sources = {
        "rated_kw": "unit:equipment[0].nameplate_kw",
        "operating_hours_per_year": "unit:equipment[0].operating_hours_per_year",
        "energy_rate_per_kwh": "unit:tariffs[0].energy_rate_per_kwh",
    }
    sources |= {
        k: f"case:{case_id}" for k in ("load_factor_pct", "baseline_efficiency_pct", "target_efficiency_pct")
    }
    return [
        ChatTurn(
            tool_calls=[_call("search_cases", query="energy efficient motor", family="efficient_motor")]
        ),
        ChatTurn(tool_calls=[_call("get_case", case_id=case_id)]),
        ChatTurn(
            tool_calls=[_call("run_calculator", name="efficient_motor", inputs=inputs, input_sources=sources)]
        ),
        ChatTurn(
            tool_calls=[
                _call(
                    "run_calculator",
                    name="finance_metrics",
                    inputs={
                        "investment": get_case(case_id).investment,
                        "annual_savings": 0.0,
                        "project_life_years": 10,
                        "discount_rate_pct": 10.0,
                    },
                    input_sources={
                        "investment": f"case:{case_id}",
                        "annual_savings": "run:run1.annual_cost_savings",
                        "project_life_years": "constant:project_life_years",
                        "discount_rate_pct": "constant:discount_rate_pct",
                    },
                )
            ]
        ),
        ChatTurn(
            tool_calls=[
                _call(
                    "propose_measure",
                    title="Replace expeller motor with IE3",
                    family="efficient_motor",
                    description="Rewound 37 kW motor to a premium-efficiency motor.",
                    calculation_run="run1",
                    finance_run="run2",
                    cited_cases=[case_id],
                    missing_inputs=["measured load factor"],
                )
            ]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
    ]


def test_full_audit_takes_every_number_from_calculators():
    case_id = _first_motor_case()
    report, _ = _run(_motor_audit_turns(case_id))
    [measure] = report.measures
    assert measure.calculator_name == "efficient_motor" and measure.technology == "efficient_motor"
    assert measure.annual_savings_value == measure.calculation.outputs["annual_cost_savings"]
    assert measure.payback_years == measure.finance.outputs["payback_years"]
    assert measure.investment == get_case(case_id).investment
    # The finance run got its savings from run1 by code, not from the 0.0 the model wrote.
    assert measure.finance.inputs["annual_savings"] == measure.annual_savings_value
    assert measure.cited_cases[0].source_id == case_id
    assert measure.input_sources["baseline_efficiency_pct"] == f"case:{case_id}"
    assert measure.missing_inputs == ["measured load factor"]


def test_held_out_cluster_never_reaches_the_model():
    report, llm = _run(_motor_audit_turns(_first_motor_case()))
    tool_results = [m["content"] for m in llm.received[-1] if m["role"] == "tool"]
    assert not any("alwar-oil-mills-cluster" in r for r in tool_results)


def _state() -> Toolset:
    return Toolset(AuditState("alwar-oil-mills-cluster", web_enabled=False), _index().search, get_case)


def test_calculator_input_needs_a_source():
    result = json.loads(
        _state().dispatch(
            "run_calculator", {"name": "efficient_motor", "inputs": MOTOR_INPUTS, "input_sources": {}}
        )
    )
    assert "input_sources must cover every input" in result["error"]


def test_case_must_be_retrieved_before_it_is_cited():
    sources = {k: "case:dpr-made-up" for k in MOTOR_INPUTS}
    result = json.loads(
        _state().dispatch(
            "run_calculator", {"name": "efficient_motor", "inputs": MOTOR_INPUTS, "input_sources": sources}
        )
    )
    assert "was not retrieved" in result["error"]


def test_measure_must_point_at_a_real_run():
    result = json.loads(
        _state().dispatch(
            "propose_measure",
            {"title": "x", "family": "vfd", "description": "x", "calculation_run": "run9", "cited_cases": []},
        )
    )
    assert "not a calculator run" in result["error"]


def test_get_case_refuses_unretrieved_and_held_out_cases():
    tools = _state()
    held_out = next(c for c in _index().chunks if c.cluster == "alwar-oil-mills-cluster").source_id
    assert "search first" in json.loads(tools.dispatch("get_case", {"case_id": held_out}))["error"]


def test_web_research_is_off_in_evaluation_and_cited_in_real_audits():
    hit = SearchHit(
        url="https://example.gov/dg-sets",
        title="DG set efficiency guide",
        text="A diesel generator loaded below 30% uses about 0.4 litres per kWh.",
    )
    research_reply = json.dumps(
        {
            "cases": [
                {
                    "result": 0,
                    "claim": "Lightly loaded DG sets burn more fuel per kWh.",
                    "quote": "A diesel generator loaded below 30% uses about 0.4 litres per kWh.",
                    "reliability": "government or standard body",
                    "figures": [{"name": "specific fuel consumption", "value": 0.4, "unit": "litre/kWh"}],
                }
            ]
        }
    )
    researcher = WebResearcher(
        ScriptedLLMClient([], completions=[research_reply]), ScriptedSearch({"dg idling": [hit]})
    )
    tools = Toolset(AuditState(None, web_enabled=True), _index().search, get_case, researcher)
    assert "research_web" in {t["function"]["name"] for t in tools.specs()}
    [case] = json.loads(tools.dispatch("research_web", {"question": "dg idling"}))["web_cases"]
    assert case["id"] == "web:1" and case["url"] == "https://example.gov/dg-sets"

    evaluation = Toolset(
        AuditState("pali-textile-cluster", web_enabled=False), _index().search, get_case, researcher
    )
    assert "research_web" not in {t["function"]["name"] for t in evaluation.specs()}


def test_web_finding_with_an_invented_quote_is_dropped():
    hit = SearchHit(url="https://example.com/a", title="A", text="Boilers waste heat.")
    reply = json.dumps(
        {"cases": [{"result": 0, "claim": "c", "quote": "Boilers save 40% always.", "reliability": "blog"}]}
    )
    researcher = WebResearcher(ScriptedLLMClient([], completions=[reply]), ScriptedSearch({"q": [hit]}))
    assert researcher.research("q") == []


def test_sameeeksha_results_are_filtered_out_of_web_research():
    hit = SearchHit(url="https://www.sameeeksha.org/pdf/dpr/x.pdf", title="DPR", text="Saving 10 lakh.")
    researcher = WebResearcher(ScriptedLLMClient([], completions=[]), ScriptedSearch({"q": [hit]}))
    assert researcher.research("q") == []


def test_loop_stops_when_the_model_stops_calling_tools():
    report, llm = _run([ChatTurn(content="I think we're done."), ChatTurn(content="Still done.")])
    assert report.measures == [] and len(llm.received) == 2


@pytest.mark.parametrize("steps", [3])
def test_loop_gives_up_after_max_steps(steps):
    turns = [ChatTurn(tool_calls=[_call("list_calculators")]) for _ in range(steps)]
    llm = ScriptedLLMClient(turns)
    report = audit(
        UNIT, "alwar-oil-mills-cluster", llm=llm, search=_index().search, get_case=get_case, max_steps=steps
    )
    assert any("Stopped after 3 steps" in n for n in report.notes)


def test_case_value_the_case_does_not_state_is_rejected():
    tools = Toolset(
        AuditState("alwar-oil-mills-cluster", web_enabled=False), _index().search, get_case, unit=UNIT
    )
    case_id = _first_motor_case()
    tools.dispatch("search_cases", {"query": "energy efficient motor"})
    sources = MOTOR_SOURCES | {"load_factor_pct": f"case:{case_id}"}
    inputs = MOTOR_INPUTS | {"load_factor_pct": 56.5}
    result = json.loads(
        tools.dispatch(
            "run_calculator", {"name": "efficient_motor", "inputs": inputs, "input_sources": sources}
        )
    )
    assert "does not appear in" in result["error"]


def test_derived_input_is_computed_by_code_from_unit_values():
    tools = Toolset(AuditState(None, web_enabled=False), _index().search, get_case, unit=UNIT)
    sources = dict(MOTOR_SOURCES)
    sources["rated_kw"] = "derived:{unit:equipment[0].nameplate_kw} * 2"
    result = json.loads(
        tools.dispatch(
            "run_calculator", {"name": "efficient_motor", "inputs": MOTOR_INPUTS, "input_sources": sources}
        )
    )
    assert tools.state.runs[result["run_id"]][0].inputs["rated_kw"] == 74.0


def test_unit_source_must_exist():
    tools = Toolset(AuditState(None, web_enabled=False), _index().search, get_case, unit=UNIT)
    sources = MOTOR_SOURCES | {"rated_kw": "unit:equipment[5].nameplate_kw"}
    result = json.loads(
        tools.dispatch(
            "run_calculator", {"name": "efficient_motor", "inputs": MOTOR_INPUTS, "input_sources": sources}
        )
    )
    assert "no item [5]" in result["error"]


def test_derived_formula_rejects_numbers_that_are_not_conversions():
    tools = Toolset(AuditState(None, web_enabled=False), _index().search, get_case, unit=UNIT)
    sources = MOTOR_SOURCES | {"load_factor_pct": "derived:{unit:spot_readings[0].value} * 0.9"}
    result = json.loads(
        tools.dispatch(
            "run_calculator", {"name": "efficient_motor", "inputs": MOTOR_INPUTS, "input_sources": sources}
        )
    )
    assert "not unit conversions" in result["error"]


def test_numeric_constant_must_be_a_named_constant():
    tools = Toolset(AuditState(None, web_enabled=False), _index().search, get_case, unit=UNIT)
    sources = MOTOR_SOURCES | {"load_factor_pct": "constant:typical load"}
    result = json.loads(
        tools.dispatch(
            "run_calculator", {"name": "efficient_motor", "inputs": MOTOR_INPUTS, "input_sources": sources}
        )
    )
    assert "unknown constant" in result["error"]


def test_measure_from_borrowed_values_is_estimated():
    report, _ = _run(_motor_audit_turns(_first_motor_case()))
    assert report.measures[0].confidence == "estimated"


def test_indicative_measure_has_no_figures_and_ranks_after_quantified_ones():
    case_id = _first_motor_case()
    turns = _motor_audit_turns(case_id)[:-1] + [
        ChatTurn(
            tool_calls=[
                _call(
                    "propose_indicative",
                    title="T5 lighting retrofit",
                    family="lighting",
                    description="Replace tube lights.",
                    cited_cases=[case_id],
                    data_needed=["lamp count", "lamp wattage"],
                )
            ]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
    ]
    report, _ = _run(turns)
    assert [m.confidence for m in report.measures] == ["estimated", "indicative"]
    lighting = report.measures[1]
    assert lighting.annual_savings_value is None and lighting.missing_inputs == ["lamp count", "lamp wattage"]


def test_answers_to_ask_user_become_citable_unit_data():
    from contracts import SpotReading

    answer = SpotReading(parameter="measured load", value=60.0, unit="%")
    tools = Toolset(
        AuditState(None, web_enabled=False), _index().search, get_case, unit=UNIT, answerer=lambda q: [answer]
    )
    reply = json.loads(tools.dispatch("ask_user", {"questions": ["What load does the motor run at?"]}))
    source = reply["answers"][0]["source"]
    assert source == "unit:spot_readings[3].value"
    result = json.loads(
        tools.dispatch(
            "run_calculator",
            {
                "name": "efficient_motor",
                "inputs": MOTOR_INPUTS,
                "input_sources": MOTOR_SOURCES | {"load_factor_pct": source},
            },
        )
    )
    assert tools.state.runs[result["run_id"]][0].inputs["load_factor_pct"] == 60.0


def test_ask_user_is_hidden_without_someone_to_answer():
    tools = Toolset(AuditState(None, web_enabled=False), _index().search, get_case, unit=UNIT)
    assert "ask_user" not in {t["function"]["name"] for t in tools.specs()}
    assert "unknown tool" in tools.dispatch("ask_user", {"questions": ["x"]})


def test_reviewer_issues_send_the_agent_back_to_fix_the_measure():
    from agent.review import Reviewer

    case_id = _first_motor_case()
    turns = _motor_audit_turns(case_id)
    fixed_sources = MOTOR_SOURCES | {"load_factor_pct": "unit:spot_readings[0].value"}
    revision = [
        ChatTurn(
            tool_calls=[
                _call(
                    "run_calculator", name="efficient_motor", inputs=MOTOR_INPUTS, input_sources=fixed_sources
                )
            ]
        ),
        ChatTurn(
            tool_calls=[
                _call(
                    "propose_measure",
                    title="Replace expeller motor with IE3",
                    family="efficient_motor",
                    description="Uses the measured load.",
                    calculation_run="run3",
                    cited_cases=[case_id],
                )
            ]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
    ]
    issue = (
        '{"issues": [{"measure": "Replace expeller motor with IE3", "problem": "load borrowed", "fix": "x"}]}'
    )
    llm = ScriptedLLMClient(turns + revision, completions=[issue])
    report = audit(
        UNIT,
        exclude_cluster="alwar-oil-mills-cluster",
        llm=llm,
        search=_index().search,
        get_case=get_case,
        reviewer=Reviewer(llm),
    )
    [measure] = report.measures
    assert measure.description == "Uses the measured load." and measure.confidence == "calculated"
    assert any("load borrowed" in n for n in report.notes)


def test_sound_review_changes_nothing():
    from agent.review import Reviewer

    case_id = _first_motor_case()
    llm = ScriptedLLMClient(_motor_audit_turns(case_id), completions=['{"issues": []}'])
    report = audit(
        UNIT,
        exclude_cluster="alwar-oil-mills-cluster",
        llm=llm,
        search=_index().search,
        get_case=get_case,
        reviewer=Reviewer(llm),
    )
    assert len(report.measures) == 1 and not any("Reviewer" in n for n in report.notes)


def test_air_density_constant_and_natural_gas_co2_work_in_toolset():
    """Volumetric air flow converts via constant:air_density_kg_per_m3 for waste_heat_recovery, and
    natural_gas fuel savings chain cleanly into co2_savings using SCM."""
    ceramic_unit = UnitBaseline.model_validate(
        {
            "unit_name": "Ceramic roller kiln",
            "sector": "ceramics",
            "cluster": "morbi-cermaic-cluster",
            "spot_readings": [
                {"parameter": "combustion_air_flow_rate", "value": 2968.0, "unit": "m3/hr"},
                {"parameter": "air_temp_rise", "value": 140.0, "unit": "C"},
                {"parameter": "operating_hours", "value": 5664.0, "unit": "hours/year"},
                {"parameter": "ng_gcv", "value": 8800.0, "unit": "kcal/SCM"},
                {"parameter": "ng_price", "value": 15.0, "unit": "Rs/SCM"},
                {"parameter": "kiln_efficiency", "value": 35.79, "unit": "%"},
                {"parameter": "specific_heat_air", "value": 0.24, "unit": "kcal/kg C"},
                {"parameter": "ng_emission_factor", "value": 1.89, "unit": "kg CO2/SCM"},
            ],
        }
    )
    tools = Toolset(AuditState(None, web_enabled=False), _index().search, get_case, unit=ceramic_unit)
    run_spec = next(t for t in tools.specs() if t["function"]["name"] == "run_calculator")
    assert "air_density_kg_per_m3" in run_spec["function"]["description"]

    whr = json.loads(
        tools.dispatch(
            "run_calculator",
            {
                "name": "waste_heat_recovery",
                "inputs": {
                    "fuel_type": "natural_gas",
                    "fuel_calorific_value_kcal": 0.0,
                    "heater_efficiency_pct": 1.0,
                    "fuel_cost_per_unit": 0.0,
                    "mass_flow_kg_per_hr": 0.0,
                    "specific_heat_kcal_per_kg_c": 0.0,
                    "temperature_gain_c": 0.0,
                    "operating_hours_per_year": 0.0,
                },
                "input_sources": {
                    "fuel_type": "constant:natural_gas",
                    "fuel_calorific_value_kcal": "unit:spot_readings[3].value",
                    "heater_efficiency_pct": "unit:spot_readings[5].value",
                    "fuel_cost_per_unit": "unit:spot_readings[4].value",
                    "mass_flow_kg_per_hr": (
                        "derived:{unit:spot_readings[0].value} * {constant:air_density_kg_per_m3}"
                    ),
                    "specific_heat_kcal_per_kg_c": "unit:spot_readings[6].value",
                    "temperature_gain_c": "unit:spot_readings[1].value",
                    "operating_hours_per_year": "unit:spot_readings[2].value",
                },
            },
        )
    )
    assert "error" not in whr
    expected_mass = 2968.0 * 1.2
    assert tools.state.runs[whr["run_id"]][0].inputs["mass_flow_kg_per_hr"] == pytest.approx(expected_mass)

    co2 = json.loads(
        tools.dispatch(
            "run_calculator",
            {
                "name": "co2_savings",
                "inputs": {
                    "energy_source": "natural_gas",
                    "annual_quantity_saved": 0.0,
                    "quantity_unit": "SCM",
                    "emission_factor_kg_co2_per_unit": 0.0,
                    "factor_source": "Explicit natural gas factor (kg CO2/SCM)",
                },
                "input_sources": {
                    "energy_source": "constant:natural_gas",
                    "annual_quantity_saved": f"run:{whr['run_id']}.annual_fuel_savings",
                    "quantity_unit": "constant:SCM",
                    "emission_factor_kg_co2_per_unit": "unit:spot_readings[7].value",
                    "factor_source": "constant:unit_spot_reading",
                },
            },
        )
    )
    assert "error" not in co2
    assert co2["outputs"]["co2_savings_tonnes_per_year"] > 0
