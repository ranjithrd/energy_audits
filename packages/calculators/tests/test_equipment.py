"""Synthetic equipment reference cases, not verified DPR reproductions."""

from fractions import Fraction

import pytest
from calculators import run
from calculators.calcs.motor import MotorInputs
from calculators.calcs.pump_fan import PumpFanInputs
from contracts import CalcResult


@pytest.fixture(params=["efficient_motor", "pump_fan_affinity"])
def equipment(request):
    if request.param == "efficient_motor":
        return request.param, {
            "rated_kw": 40,
            "load_factor_pct": 50,
            "baseline_efficiency_pct": 80,
            "target_efficiency_pct": 100,
            "operating_hours_per_year": 2000,
            "energy_rate_per_kwh": 4,
        }
    return request.param, {
        "motor_kw": 16,
        "current_flow_pct": 100,
        "required_flow_pct": 50,
        "operating_hours_per_year": 2000,
        "energy_rate_per_kwh": 4,
    }


def test_independent_reference_case(equipment):
    name, inputs = equipment
    result = run(name, inputs)
    # Motor: 20 kW shaft output needs 25 kW before, 20 kW after.
    # Pump: half speed reduces electrical input from 16 kW to 2 kW.
    energy = 10000 if name == "efficient_motor" else 28000
    assert result.outputs == {"annual_energy_savings_kwh": energy, "annual_cost_savings": energy * 4}


def test_second_motor_case_uses_percentages():
    result = run(
        "efficient_motor",
        {
            "rated_kw": 30,
            "load_factor_pct": 75,
            "baseline_efficiency_pct": 75,
            "target_efficiency_pct": 90,
            "operating_hours_per_year": 3000,
            "energy_rate_per_kwh": 6,
        },
    )
    # 22.5 kW mechanical load: 30 kW before and 25 kW after.
    assert result.outputs["annual_energy_savings_kwh"] == pytest.approx(15000)
    assert result.outputs["annual_cost_savings"] == pytest.approx(90000)


def test_second_pump_case_uses_relative_flow():
    result = run(
        "pump_fan_affinity",
        {
            "motor_kw": 27,
            "current_flow_pct": 90,
            "required_flow_pct": 60,
            "operating_hours_per_year": 1000,
            "energy_rate_per_kwh": 5,
        },
    )
    # Ratio 2/3 leaves 8 kW, saving 19 kW.
    assert result.outputs["annual_energy_savings_kwh"] == pytest.approx(19000)
    assert result.outputs["annual_cost_savings"] == pytest.approx(95000)


@pytest.mark.parametrize("required", [0, 20, 50, 80, 100])
def test_pump_matches_rational_reference(required):
    result = run(
        "pump_fan_affinity",
        {
            "motor_kw": 20,
            "current_flow_pct": 80,
            "required_flow_pct": required,
            "operating_hours_per_year": 1000,
            "energy_rate_per_kwh": 2,
        },
    )
    expected = 20000 * (1 - Fraction(required, 80) ** 3)
    assert result.outputs["annual_energy_savings_kwh"] == pytest.approx(float(expected))


def test_unchanged_and_worse_operation(equipment):
    name, inputs = equipment
    baseline, target = (
        ("baseline_efficiency_pct", "target_efficiency_pct")
        if name == "efficient_motor"
        else ("current_flow_pct", "required_flow_pct")
    )
    inputs[target] = inputs[baseline]
    assert run(name, inputs).outputs["annual_energy_savings_kwh"] == 0
    inputs[baseline], inputs[target] = (100, 80) if name == "efficient_motor" else (50, 100)
    assert run(name, inputs).outputs["annual_energy_savings_kwh"] < 0


@pytest.mark.parametrize("field", ["operating_hours_per_year", "energy_rate_per_kwh", "power"])
def test_zero_inputs(equipment, field):
    name, inputs = equipment
    if field == "power":
        field = "rated_kw" if name == "efficient_motor" else "motor_kw"
    inputs[field] = 0
    result = run(name, inputs)
    assert result.outputs["annual_cost_savings"] == 0
    if field != "energy_rate_per_kwh":
        assert result.outputs["annual_energy_savings_kwh"] == 0


@pytest.mark.parametrize("value", [None, True, "20", float("nan"), float("inf"), float("-inf"), -1])
def test_invalid_numeric_values_in_every_field(equipment, value):
    name, inputs = equipment
    for field in inputs:
        with pytest.raises(ValueError):
            run(name, {**inputs, field: value})


def test_missing_and_unknown_fields(equipment):
    name, inputs = equipment
    for field in inputs:
        with pytest.raises(ValueError, match="missing required inputs"):
            run(name, {key: value for key, value in inputs.items() if key != field})
    with pytest.raises(ValueError):
        run(name, {**inputs, "typo": 5})


def test_percentage_and_hours_bounds(equipment):
    name, inputs = equipment
    for field in inputs:
        if field.endswith("_pct"):
            with pytest.raises(ValueError):
                run(name, {**inputs, field: 101})
            if "efficiency" in field or field == "current_flow_pct":
                with pytest.raises(ValueError):
                    run(name, {**inputs, field: 0})
    with pytest.raises(ValueError):
        run(name, {**inputs, "operating_hours_per_year": 8785})
    assert run(name, {**inputs, "operating_hours_per_year": 8784}).outputs["annual_cost_savings"] > 0


def test_overflow_is_rejected(equipment):
    name, inputs = equipment
    field = "rated_kw" if name == "efficient_motor" else "motor_kw"
    with pytest.raises(ValueError, match="non-finite"):
        run(name, {**inputs, field: 1e308, "energy_rate_per_kwh": 1e308})
    denominator = "baseline_efficiency_pct" if name == "efficient_motor" else "current_flow_pct"
    with pytest.raises(ValueError, match="non-finite"):
        run(name, {**inputs, denominator: 5e-324})


def test_hours_and_tariff_scaling(equipment):
    name, inputs = equipment
    original = run(name, inputs).outputs
    doubled = run(name, {**inputs, "operating_hours_per_year": 4000}).outputs
    assert doubled["annual_energy_savings_kwh"] == pytest.approx(2 * original["annual_energy_savings_kwh"])
    repriced = run(name, {**inputs, "energy_rate_per_kwh": 8}).outputs
    assert repriced["annual_energy_savings_kwh"] == original["annual_energy_savings_kwh"]
    assert repriced["annual_cost_savings"] == pytest.approx(2 * original["annual_cost_savings"])


def test_serialization_trace_and_schema(equipment):
    name, inputs = equipment
    copy = inputs.copy()
    result = run(name, inputs)
    assert inputs == copy
    assert result.inputs == copy
    assert result.calculator_name == name
    assert CalcResult.model_validate_json(result.model_dump_json()) == result
    trace = "\n".join(result.trace)
    assert "kWh/year" in trace and "currency/year" in trace
    assert "annual_cost_savings" in trace
    model = MotorInputs if name == "efficient_motor" else PumpFanInputs
    schema = model.model_json_schema()
    assert set(schema["required"]) == set(inputs)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["operating_hours_per_year"]["maximum"] == 8784


def test_motor_zero_load():
    inputs = {
        "rated_kw": 40,
        "load_factor_pct": 0,
        "baseline_efficiency_pct": 80,
        "target_efficiency_pct": 100,
        "operating_hours_per_year": 2000,
        "energy_rate_per_kwh": 4,
    }
    assert run("efficient_motor", inputs).outputs["annual_energy_savings_kwh"] == 0


def test_pump_close_flows_retain_small_savings():
    inputs = {
        "motor_kw": 20,
        "current_flow_pct": 80,
        "required_flow_pct": 79.99999999,
        "operating_hours_per_year": 1000,
        "energy_rate_per_kwh": 2,
    }
    assert run("pump_fan_affinity", inputs).outputs["annual_energy_savings_kwh"] > 0
