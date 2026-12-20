"""Synthetic resistance-network checks, not verified DPR examples."""

from decimal import Decimal, localcontext
from math import log
from random import Random

import pytest
from calculators import run
from calculators.calcs.insulation import InsulationInputs
from contracts import CalcResult


@pytest.fixture
def inputs():
    return {
        "geometry": "plane",
        "surface_area_m2": 10,
        "surface_temp_c": 120,
        "ambient_temp_c": 20,
        "insulation_thickness_mm": 50,
        "operating_hours_per_year": 2000,
        "fuel_cost_per_unit_energy": 2,
        "insulation_conductivity_w_mk": 0.05,
        "surface_heat_transfer_coefficient_w_m2k": 10,
        "heat_supply_efficiency_pct": 80,
    }


def test_plane_worked_example(inputs):
    result = run("insulation_heat_loss", inputs)
    # Bare loss = 10,000 W; R_after = 1.1 m2 K/W; insulated loss = 10,000/11 W.
    heat = (10000 - 10000 / 11) * 2
    assert result.outputs["annual_heat_loss_savings"] == pytest.approx(heat)
    assert result.outputs["annual_cost_savings"] == pytest.approx(heat / 0.8 * 2)


def test_pipe_worked_example(inputs):
    result = run("insulation_heat_loss", {**inputs, "geometry": "cylinder", "pipe_outer_diameter_m": 0.1})
    # r=0.05, r_outer=0.1: per-bare-area resistance = ln(2) + 0.05.
    after_w = 1000 / (log(2) + 0.05)
    heat = (10000 - after_w) * 2
    assert result.outputs["annual_heat_loss_savings"] == pytest.approx(heat)
    assert result.outputs["annual_cost_savings"] == pytest.approx(heat / 0.8 * 2)


def test_small_pipe_can_increase_heat_loss(inputs):
    result = run(
        "insulation_heat_loss",
        {
            **inputs,
            "geometry": "cylinder",
            "pipe_outer_diameter_m": 0.01,
            "insulation_thickness_mm": 1,
            "insulation_conductivity_w_mk": 0.1,
            "surface_heat_transfer_coefficient_w_m2k": 5,
        },
    )
    assert result.outputs["annual_heat_loss_savings"] < 0
    assert result.outputs["annual_cost_savings"] < 0


@pytest.mark.parametrize("geometry", ["plane", "cylinder"])
@pytest.mark.parametrize("field", ["surface_area_m2", "insulation_thickness_mm", "operating_hours_per_year"])
def test_zero_savings(inputs, geometry, field):
    inputs.update(geometry=geometry)
    if geometry == "cylinder":
        inputs["pipe_outer_diameter_m"] = 0.1
    inputs[field] = 0
    result = run("insulation_heat_loss", inputs)
    assert result.outputs["annual_heat_loss_savings"] == 0
    assert result.outputs["annual_cost_savings"] == 0


def test_equal_temperatures_and_zero_price(inputs):
    equal = run("insulation_heat_loss", {**inputs, "surface_temp_c": 20})
    assert equal.outputs["annual_heat_loss_savings"] == 0
    free = run("insulation_heat_loss", {**inputs, "fuel_cost_per_unit_energy": 0})
    assert free.outputs["annual_cost_savings"] == 0
    assert free.outputs["annual_heat_loss_savings"] > 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("geometry", "sphere"),
        ("surface_area_m2", -1),
        ("surface_temp_c", -274),
        ("ambient_temp_c", -274),
        ("insulation_thickness_mm", -1),
        ("operating_hours_per_year", 8785),
        ("insulation_conductivity_w_mk", 0),
        ("surface_heat_transfer_coefficient_w_m2k", 0),
        ("heat_supply_efficiency_pct", 0),
        ("heat_supply_efficiency_pct", 101),
        ("fuel_cost_per_unit_energy", -1),
        ("surface_temp_c", 10),
    ],
)
def test_invalid_domains(inputs, field, value):
    with pytest.raises(ValueError):
        run("insulation_heat_loss", {**inputs, field: value})


@pytest.mark.parametrize("value", [True, False, "10", None, float("nan"), float("inf"), float("-inf")])
def test_strict_numeric_inputs(inputs, value):
    for field in inputs:
        if field != "geometry":
            with pytest.raises(ValueError):
                run("insulation_heat_loss", {**inputs, field: value})


def test_geometry_rules(inputs):
    with pytest.raises(ValueError, match="requires"):
        run("insulation_heat_loss", {**inputs, "geometry": "cylinder"})
    with pytest.raises(ValueError, match="only applicable"):
        run("insulation_heat_loss", {**inputs, "pipe_outer_diameter_m": 0.1})
    with pytest.raises(ValueError):
        run("insulation_heat_loss", {**inputs, "geometry": "cylinder", "pipe_outer_diameter_m": 0})


def test_missing_and_extra_fields(inputs):
    for field in inputs:
        with pytest.raises(ValueError, match="missing required inputs"):
            run("insulation_heat_loss", {key: value for key, value in inputs.items() if key != field})
    with pytest.raises(ValueError):
        run("insulation_heat_loss", {**inputs, "fuel_cost_per_kg": 4})


@pytest.mark.parametrize(
    "overrides",
    [
        {"surface_area_m2": 1e308},
        {"fuel_cost_per_unit_energy": 1e308},
        {"insulation_conductivity_w_mk": 5e-324},
        {"geometry": "cylinder", "pipe_outer_diameter_m": 5e-324},
    ],
)
def test_nonfinite_results_rejected(inputs, overrides):
    with pytest.raises(ValueError):
        run("insulation_heat_loss", {**inputs, **overrides})


@pytest.mark.parametrize("geometry", ["plane", "cylinder"])
def test_five_hundred_decimal_resistance_networks(inputs, geometry):
    rng = Random(53)
    with localcontext() as context:
        context.prec = 60
        for _ in range(500):
            area = Decimal(rng.randint(1, 1000)) / 10
            thickness = Decimal(rng.randint(0, 500)) / 1000
            k = Decimal(rng.randint(1, 100)) / 1000
            h = Decimal(rng.randint(1, 300)) / 10
            temp = Decimal(rng.randint(20, 300))
            r = Decimal(rng.randint(1, 100)) / 100
            resistance = thickness / k + 1 / h
            if geometry == "cylinder":
                resistance = r * ((r + thickness) / r).ln() / k + r / ((r + thickness) * h)
            before = area * temp * h
            after = area * temp / resistance
            expected = (before - after) * 2
            case = {
                **inputs,
                "geometry": geometry,
                "surface_area_m2": float(area),
                "surface_temp_c": float(temp + 20),
                "insulation_thickness_mm": float(thickness * 1000),
                "insulation_conductivity_w_mk": float(k),
                "surface_heat_transfer_coefficient_w_m2k": float(h),
            }
            if geometry == "cylinder":
                case["pipe_outer_diameter_m"] = float(2 * r)
            result = run("insulation_heat_loss", case)
            assert result.outputs["annual_heat_loss_savings"] == pytest.approx(
                float(expected),
                rel=1e-10,
                abs=1e-8,
            )
            assert result.outputs["annual_cost_savings"] == pytest.approx(
                float(expected / Decimal("0.8") * 2),
            )


def test_plane_thickness_and_efficiency_scaling(inputs):
    original = run("insulation_heat_loss", inputs).outputs
    thicker = run("insulation_heat_loss", {**inputs, "insulation_thickness_mm": 100}).outputs
    assert thicker["annual_heat_loss_savings"] > original["annual_heat_loss_savings"]
    efficient = run("insulation_heat_loss", {**inputs, "heat_supply_efficiency_pct": 40}).outputs
    assert efficient["annual_heat_loss_savings"] == original["annual_heat_loss_savings"]
    assert efficient["annual_cost_savings"] == pytest.approx(2 * original["annual_cost_savings"])


def test_serialization_schema_and_input_preservation(inputs):
    original = inputs.copy()
    result = run("insulation_heat_loss", inputs)
    assert inputs == original and result.inputs == original
    assert CalcResult.model_validate_json(result.model_dump_json()) == result
    assert "kWh useful heat/year" in " ".join(result.trace)
    assert "currency/kWh fuel input" in " ".join(result.trace)
    schema = InsulationInputs.model_json_schema()
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(inputs)


@pytest.mark.parametrize("geometry", ["plane", "cylinder"])
@pytest.mark.parametrize(
    "field",
    [
        "surface_area_m2",
        "operating_hours_per_year",
        "fuel_cost_per_unit_energy",
    ],
)
def test_linear_scaling(inputs, geometry, field):
    if geometry == "cylinder":
        inputs.update(geometry=geometry, pipe_outer_diameter_m=0.1)
    original = run("insulation_heat_loss", inputs).outputs
    doubled = run("insulation_heat_loss", {**inputs, field: 2 * inputs[field]}).outputs
    if field == "fuel_cost_per_unit_energy":
        assert doubled["annual_heat_loss_savings"] == original["annual_heat_loss_savings"]
    else:
        assert doubled["annual_heat_loss_savings"] == pytest.approx(2 * original["annual_heat_loss_savings"])
    assert doubled["annual_cost_savings"] == pytest.approx(2 * original["annual_cost_savings"])


def test_temperature_offset_preserves_difference(inputs):
    original = run("insulation_heat_loss", inputs).outputs
    shifted = run("insulation_heat_loss", {**inputs, "surface_temp_c": 220, "ambient_temp_c": 120}).outputs
    assert shifted == original


def test_tiny_plane_thickness_retains_small_positive_savings(inputs):
    result = run("insulation_heat_loss", {**inputs, "insulation_thickness_mm": 1e-12})
    assert result.outputs["annual_heat_loss_savings"] > 0
