"""Deterministic numerical checks against independent high-precision balances.

These synthetic inputs exercise arithmetic, not field performance or DPR accuracy.
"""

from decimal import Decimal, localcontext
from random import Random

import pytest
from calculators import run
from calculators.calcs.boiler import BoilerInputs
from calculators.calcs.motor import MotorInputs
from calculators.calcs.pump_fan import PumpFanInputs


@pytest.mark.parametrize("family", ["boiler_combustion", "efficient_motor", "pump_fan_affinity"])
def test_thousand_cases_against_decimal_energy_balances(family):
    rng = Random(20261102)
    with localcontext() as context:
        context.prec = 60
        for case in range(1000):
            baseline = Decimal(rng.randint(100, 10000)) / 100
            target = Decimal(rng.randint(100, 10000)) / 100
            quantity = Decimal(rng.randint(0, 10000000)) / 100
            price = Decimal(rng.randint(0, 20000)) / 100
            hours = Decimal(rng.randint(0, 8784))
            load = Decimal(rng.randint(0, 10000)) / 100
            if family == "boiler_combustion":
                inputs = {
                    "fuel_type": "test_fuel",
                    "annual_fuel_consumption": float(quantity),
                    "fuel_cost_per_unit": float(price),
                    "baseline_efficiency_pct": float(baseline),
                    "target_efficiency_pct": float(target),
                }
                useful_heat = quantity * baseline / 100
                target_fuel = useful_heat / (target / 100)
                expected = quantity - target_fuel
                output_name = "annual_fuel_savings"
            elif family == "efficient_motor":
                inputs = {
                    "rated_kw": float(quantity),
                    "load_factor_pct": float(load),
                    "baseline_efficiency_pct": float(baseline),
                    "target_efficiency_pct": float(target),
                    "operating_hours_per_year": float(hours),
                    "energy_rate_per_kwh": float(price),
                }
                shaft_power = quantity * load / 100
                before = shaft_power / (baseline / 100)
                after = shaft_power / (target / 100)
                expected = (before - after) * hours
                output_name = "annual_energy_savings_kwh"
            else:
                inputs = {
                    "motor_kw": float(quantity),
                    "current_flow_pct": float(baseline),
                    "required_flow_pct": float(target),
                    "operating_hours_per_year": float(hours),
                    "energy_rate_per_kwh": float(price),
                }
                target_power = quantity * (target / baseline) ** 3
                expected = (quantity - target_power) * hours
                output_name = "annual_energy_savings_kwh"
            result = run(family, inputs)
            assert result.outputs[output_name] == pytest.approx(float(expected), rel=1e-11, abs=1e-8), case
            assert result.outputs["annual_cost_savings"] == pytest.approx(
                float(expected * price),
                rel=1e-11,
                abs=1e-8,
            ), case


@pytest.mark.parametrize("baseline,target", [(60, 80), (80, 60), (80, 80)])
def test_boiler_unit_rescaling_preserves_cost(baseline, target):
    inputs = {
        "fuel_type": "test_fuel",
        "annual_fuel_consumption": 12000,
        "fuel_cost_per_unit": 3,
        "baseline_efficiency_pct": baseline,
        "target_efficiency_pct": target,
    }
    original = run("boiler_combustion", inputs)
    rescaled = run(
        "boiler_combustion",
        {
            **inputs,
            "annual_fuel_consumption": 12,
            "fuel_cost_per_unit": 3000,
        },
    )
    assert rescaled.outputs["annual_cost_savings"] == pytest.approx(original.outputs["annual_cost_savings"])
    assert rescaled.outputs["annual_fuel_savings"] == pytest.approx(
        original.outputs["annual_fuel_savings"] / 1000,
    )


def test_pump_same_relative_flow_gives_same_savings():
    inputs = {
        "motor_kw": 22,
        "current_flow_pct": 100,
        "required_flow_pct": 70,
        "operating_hours_per_year": 3000,
        "energy_rate_per_kwh": 8,
    }
    result = run("pump_fan_affinity", inputs)
    rescaled = run("pump_fan_affinity", {**inputs, "current_flow_pct": 50, "required_flow_pct": 35})
    assert rescaled.outputs == result.outputs


@pytest.mark.parametrize(
    "field",
    [
        "annual_fuel_consumption",
        "fuel_cost_per_unit",
        "baseline_efficiency_pct",
        "target_efficiency_pct",
    ],
)
@pytest.mark.parametrize("value", [None, True, False, "80", float("nan"), float("inf"), float("-inf")])
def test_boiler_rejects_invalid_types_in_every_numeric_field(field, value):
    inputs = {
        "fuel_type": "test_fuel",
        "annual_fuel_consumption": 10000,
        "fuel_cost_per_unit": 5,
        "baseline_efficiency_pct": 60,
        "target_efficiency_pct": 80,
    }
    with pytest.raises(ValueError):
        run("boiler_combustion", {**inputs, field: value})


@pytest.mark.parametrize(
    "field",
    [
        "fuel_type",
        "annual_fuel_consumption",
        "fuel_cost_per_unit",
        "baseline_efficiency_pct",
        "target_efficiency_pct",
    ],
)
def test_boiler_every_required_input_is_checked(field):
    inputs = {
        "fuel_type": "test_fuel",
        "annual_fuel_consumption": 10000,
        "fuel_cost_per_unit": 5,
        "baseline_efficiency_pct": 60,
        "target_efficiency_pct": 80,
    }
    del inputs[field]
    with pytest.raises(ValueError, match="missing required inputs"):
        run("boiler_combustion", inputs)


@pytest.mark.parametrize("family", ["boiler_combustion", "efficient_motor", "pump_fan_affinity"])
def test_numeric_extremes_never_return_nonfinite_results(family):
    if family == "boiler_combustion":
        inputs = {
            "fuel_type": "test_fuel",
            "annual_fuel_consumption": 1e308,
            "fuel_cost_per_unit": 1e308,
            "baseline_efficiency_pct": 100,
            "target_efficiency_pct": 5e-324,
        }
    elif family == "efficient_motor":
        inputs = {
            "rated_kw": 1e308,
            "load_factor_pct": 100,
            "baseline_efficiency_pct": 5e-324,
            "target_efficiency_pct": 100,
            "operating_hours_per_year": 8784,
            "energy_rate_per_kwh": 1e308,
        }
    else:
        inputs = {
            "motor_kw": 1e308,
            "current_flow_pct": 5e-324,
            "required_flow_pct": 100,
            "operating_hours_per_year": 8784,
            "energy_rate_per_kwh": 1e308,
        }
    with pytest.raises(ValueError, match="non-finite"):
        run(family, inputs)


@pytest.mark.parametrize(
    "model,field",
    [
        (BoilerInputs, "target_efficiency_pct"),
        (MotorInputs, "baseline_efficiency_pct"),
        (PumpFanInputs, "current_flow_pct"),
    ],
)
def test_json_schema_excludes_zero_denominators(model, field):
    property_schema = model.model_json_schema()["properties"][field]
    assert property_schema["exclusiveMinimum"] == 0
    assert property_schema["maximum"] == 100
