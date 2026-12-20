"""Synthetic, independently worked cases; these do not verify the Pali DPR."""

import pytest
from calculators import run
from calculators.calcs.boiler import BoilerInputs, calc
from contracts import CalcResult


@pytest.fixture
def inputs():
    return {
        "fuel_type": "furnace_oil",
        "annual_fuel_consumption": 10000,
        "fuel_cost_per_unit": 5,
        "baseline_efficiency_pct": 60,
        "target_efficiency_pct": 80,
    }


@pytest.mark.parametrize(
    ("baseline", "target", "fuel_saved", "cost_saved"),
    [(60, 80, 2500, 12500), (80, 100, 2000, 10000), (80, 80, 0, 0), (80, 60, -10000 / 3, -50000 / 3)],
)
def test_fixed_useful_heat_cases(inputs, baseline, target, fuel_saved, cost_saved):
    inputs.update(baseline_efficiency_pct=baseline, target_efficiency_pct=target)
    result = run("boiler_combustion", inputs)
    assert result.outputs["annual_fuel_savings"] == pytest.approx(fuel_saved)
    assert result.outputs["annual_cost_savings"] == pytest.approx(cost_saved)
    remaining_fuel = inputs["annual_fuel_consumption"] - result.outputs["annual_fuel_savings"]
    assert remaining_fuel * target == pytest.approx(inputs["annual_fuel_consumption"] * baseline)


@pytest.mark.parametrize("field", ["annual_fuel_consumption", "fuel_cost_per_unit"])
def test_zero_quantity_or_price(inputs, field):
    inputs[field] = 0
    result = calc(inputs)
    assert result.outputs["annual_cost_savings"] == 0
    assert result.outputs["annual_fuel_savings"] == (0 if field == "annual_fuel_consumption" else 2500)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("baseline_efficiency_pct", 0),
        ("target_efficiency_pct", 0),
        ("baseline_efficiency_pct", -1),
        ("target_efficiency_pct", 101),
        ("baseline_efficiency_pct", 101),
        ("annual_fuel_consumption", -1),
        ("fuel_cost_per_unit", -1),
        ("annual_fuel_consumption", float("nan")),
        ("target_efficiency_pct", float("inf")),
        ("fuel_cost_per_unit", float("-inf")),
        ("annual_fuel_consumption", True),
        ("baseline_efficiency_pct", True),
        ("fuel_cost_per_unit", "5"),
        ("fuel_cost_per_unit", None),
        ("fuel_type", "   "),
        ("fuel_type", 10),
    ],
)
def test_invalid_values(inputs, field, value):
    inputs[field] = value
    with pytest.raises(ValueError):
        run("boiler_combustion", inputs)


def test_unknown_field_and_missing_input(inputs):
    with pytest.raises(ValueError):
        calc({**inputs, "target_efficiency": 80})
    del inputs["target_efficiency_pct"]
    with pytest.raises(ValueError, match="missing required inputs"):
        run("boiler_combustion", inputs)


def test_finite_inputs_cannot_overflow_outputs(inputs):
    inputs.update(annual_fuel_consumption=1e308, fuel_cost_per_unit=1e308)
    with pytest.raises(ValueError, match="non-finite"):
        calc(inputs)


def test_trace_serialization_and_input_preservation(inputs):
    original = inputs.copy()
    result = run("boiler_combustion", inputs)
    assert inputs == original
    assert result.calculator_name == "boiler_combustion"
    assert result.inputs == original
    assert CalcResult.model_validate_json(result.model_dump_json()) == result
    trace = "\n".join(result.trace)
    for term in ["constant annual useful heat", "60.0", "80.0", "2500.0", "12500.0", "currency/year"]:
        assert term in trace


def test_internal_schema_declares_required_fields_and_bounds(inputs):
    schema = BoilerInputs.model_json_schema()
    assert set(schema["required"]) == set(inputs)
    assert schema["additionalProperties"] is False
    efficiency = schema["properties"]["target_efficiency_pct"]
    assert efficiency["exclusiveMinimum"] == 0
    assert efficiency["maximum"] == 100


def test_close_efficiencies_retain_small_savings(inputs):
    inputs.update(baseline_efficiency_pct=80, target_efficiency_pct=80.00000001)
    assert calc(inputs).outputs["annual_fuel_savings"] > 0
