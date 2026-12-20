"""Synthetic compressor examples, not verified Alwar reproduction."""

from decimal import Decimal, localcontext
from random import Random

import pytest
from calculators import run
from calculators.calcs.compressed_air import CompressedAirInputs
from contracts import CalcResult


@pytest.fixture
def inputs():
    return {
        "compressor_kw": 50,
        "load_factor_pct": 80,
        "operating_hours_per_year": 2000,
        "energy_rate_per_kwh": 5,
        "vfd_savings_fraction": 0.25,
        "savings_basis": "Synthetic test: 40 kW baseline and 30 kW target average electrical input",
    }


def test_worked_electrical_energy_balance(inputs):
    result = run("compressed_air_vfd", inputs)
    # Before: 40 kW * 2000 hours; after: 30 kW * 2000 hours.
    assert result.outputs == {"annual_energy_savings_kwh": 20000, "annual_cost_savings": 100000}


def test_second_worked_case(inputs):
    result = run(
        "compressed_air_vfd",
        {
            **inputs,
            "compressor_kw": 30,
            "load_factor_pct": 50,
            "operating_hours_per_year": 3000,
            "energy_rate_per_kwh": 8,
            "vfd_savings_fraction": 0.20,
        },
    )
    assert result.outputs["annual_energy_savings_kwh"] == pytest.approx(9000)
    assert result.outputs["annual_cost_savings"] == pytest.approx(72000)


@pytest.mark.parametrize(
    "field",
    [
        "compressor_kw",
        "load_factor_pct",
        "operating_hours_per_year",
        "vfd_savings_fraction",
    ],
)
def test_zero_energy_cases(inputs, field):
    result = run("compressed_air_vfd", {**inputs, field: 0})
    assert result.outputs == {"annual_energy_savings_kwh": 0, "annual_cost_savings": 0}


def test_zero_tariff_and_full_savings(inputs):
    result = run("compressed_air_vfd", {**inputs, "vfd_savings_fraction": 1, "energy_rate_per_kwh": 0})
    assert result.outputs == {"annual_energy_savings_kwh": 80000, "annual_cost_savings": 0}


def test_context_is_not_added_as_extra_savings(inputs):
    original = run("compressed_air_vfd", inputs)
    with_context = run("compressed_air_vfd", {**inputs, "leak_pct": 20, "pressure_reduction_bar": 1})
    assert with_context.outputs == original.outputs
    assert "nothing is added separately" in " ".join(with_context.trace)
    assert with_context.inputs["leak_pct"] == 20


@pytest.mark.parametrize(
    "field,value",
    [
        ("compressor_kw", -1),
        ("load_factor_pct", -1),
        ("load_factor_pct", 101),
        ("operating_hours_per_year", -1),
        ("operating_hours_per_year", 8785),
        ("energy_rate_per_kwh", -1),
        ("vfd_savings_fraction", -0.1),
        ("vfd_savings_fraction", 1.1),
        ("leak_pct", -1),
        ("leak_pct", 101),
        ("pressure_reduction_bar", -1),
        ("savings_basis", " "),
        ("savings_basis", 12),
    ],
)
def test_invalid_fields(inputs, field, value):
    with pytest.raises(ValueError):
        run("compressed_air_vfd", {**inputs, field: value})


@pytest.mark.parametrize("value", [True, False, "50", float("nan"), float("inf"), float("-inf")])
def test_numeric_types(inputs, value):
    fields = [
        "compressor_kw",
        "load_factor_pct",
        "operating_hours_per_year",
        "energy_rate_per_kwh",
        "vfd_savings_fraction",
        "leak_pct",
        "pressure_reduction_bar",
    ]
    for field in fields:
        with pytest.raises(ValueError):
            run("compressed_air_vfd", {**inputs, field: value})


def test_required_inputs_and_unknown_fields(inputs):
    for field in inputs:
        with pytest.raises(ValueError, match="missing required inputs"):
            run("compressed_air_vfd", {key: value for key, value in inputs.items() if key != field})
        with pytest.raises(ValueError):
            run("compressed_air_vfd", {**inputs, field: None})
    with pytest.raises(ValueError):
        run("compressed_air_vfd", {**inputs, "assumed_vfd_saving": 30})


@pytest.mark.parametrize(
    "overrides",
    [
        {"compressor_kw": 1e308},
        {"energy_rate_per_kwh": 1e308},
    ],
)
def test_overflow_rejected(inputs, overrides):
    with pytest.raises(ValueError, match="non-finite"):
        run("compressed_air_vfd", {**inputs, **overrides})


def test_hours_tariff_scaling(inputs):
    original = run("compressed_air_vfd", inputs).outputs
    doubled = run("compressed_air_vfd", {**inputs, "operating_hours_per_year": 4000}).outputs
    assert doubled["annual_energy_savings_kwh"] == 2 * original["annual_energy_savings_kwh"]
    repriced = run("compressed_air_vfd", {**inputs, "energy_rate_per_kwh": 10}).outputs
    assert repriced["annual_energy_savings_kwh"] == original["annual_energy_savings_kwh"]
    assert repriced["annual_cost_savings"] == 2 * original["annual_cost_savings"]


def test_thousand_decimal_balances(inputs):
    rng = Random(80)
    with localcontext() as context:
        context.prec = 60
        for _ in range(1000):
            power = Decimal(rng.randint(0, 100000)) / 100
            load = Decimal(rng.randint(0, 10000)) / 100
            hours = rng.randint(0, 8784)
            fraction = Decimal(rng.randint(0, 10000)) / 10000
            price = Decimal(rng.randint(0, 10000)) / 100
            baseline = power * load / 100 * hours
            after = baseline * (1 - fraction)
            expected = baseline - after
            result = run(
                "compressed_air_vfd",
                {
                    **inputs,
                    "compressor_kw": float(power),
                    "load_factor_pct": float(load),
                    "operating_hours_per_year": hours,
                    "vfd_savings_fraction": float(fraction),
                    "energy_rate_per_kwh": float(price),
                },
            )
            saved = result.outputs["annual_energy_savings_kwh"]
            assert saved == pytest.approx(float(expected), rel=1e-12, abs=1e-9)
            assert 0 <= saved <= float(baseline) * (1 + 1e-14)
            assert result.outputs["annual_cost_savings"] == pytest.approx(float(expected * price), rel=1e-12)


def test_schema_serialization_and_trace(inputs):
    original = inputs.copy()
    result = run("compressed_air_vfd", inputs)
    assert inputs == original and result.inputs == original
    assert CalcResult.model_validate_json(result.model_dump_json()) == result
    schema = CompressedAirInputs.model_json_schema()
    assert set(schema["required"]) == set(inputs)
    assert schema["additionalProperties"] is False
    assert schema["properties"]["vfd_savings_fraction"]["maximum"] == 1
    assert "not verified here" in " ".join(result.trace)
