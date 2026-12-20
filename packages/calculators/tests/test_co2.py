"""Conversion tests; explicit fuel factors below are synthetic unless identified otherwise."""

from decimal import Decimal, localcontext
from itertools import product
from math import isfinite, ldexp, ulp
from random import Random

import pytest
from calculators import run
from calculators.calcs.co2 import CEA_SOURCE, CO2Inputs
from contracts import CalcResult


def test_pinned_cea_grid_factor():
    result = run("co2_savings", {"energy_source": "grid_electricity", "annual_quantity_saved": 10000})
    assert result.outputs["co2_savings_tonnes_per_year"] == pytest.approx(7.10)
    assert result.inputs["quantity_unit"] == "kWh"
    assert result.inputs["factor_source"] == CEA_SOURCE
    assert "FY 2024-25" in " ".join(result.trace)


@pytest.fixture
def fuel():
    return {
        "energy_source": "diesel",
        "annual_quantity_saved": 1000,
        "quantity_unit": "litre",
        "emission_factor_kg_co2_per_unit": 2.5,
        "factor_source": "Synthetic test factor, kg CO2/litre",
    }


@pytest.mark.parametrize(
    "source,unit",
    [
        ("furnace_oil", "kg"),
        ("furnace_oil", "litre"),
        ("diesel", "kg"),
        ("diesel", "litre"),
        ("coal", "kg"),
        ("biomass", "kg"),
        ("hard_coke", "kg"),
        ("natural_gas", "SCM"),
        ("natural_gas", "kg"),
        ("grid_electricity", "kWh"),
    ],
)
def test_explicit_factors(fuel, source, unit):
    result = run("co2_savings", {**fuel, "energy_source": source, "quantity_unit": unit})
    assert result.outputs["co2_savings_tonnes_per_year"] == 2.5
    if source == "biomass":
        assert "biogenic" in " ".join(result.trace)


@pytest.mark.parametrize("quantity,expected", [(0, 0), (-1000, -2.5), (2000, 5)])
def test_zero_negative_and_scaling(fuel, quantity, expected):
    assert (
        run("co2_savings", {**fuel, "annual_quantity_saved": quantity}).outputs["co2_savings_tonnes_per_year"]
        == expected
    )


def test_explicit_zero_factor_is_not_replaced(fuel):
    result = run("co2_savings", {**fuel, "emission_factor_kg_co2_per_unit": 0})
    assert result.outputs["co2_savings_tonnes_per_year"] == 0


@pytest.mark.parametrize("source", ["furnace_oil", "diesel", "coal", "biomass", "hard_coke", "natural_gas"])
@pytest.mark.parametrize("missing", ["quantity_unit", "emission_factor_kg_co2_per_unit", "factor_source"])
def test_fuels_require_units_and_sourced_factors(fuel, source, missing):
    inputs = {**fuel, "energy_source": source, "quantity_unit": "SCM" if source == "natural_gas" else "kg"}
    del inputs[missing]
    with pytest.raises(ValueError, match="require"):
        run("co2_savings", inputs)


@pytest.mark.parametrize(
    "source,unit",
    [
        ("grid_electricity", "kg"),
        ("grid_electricity", "litre"),
        ("diesel", "kWh"),
        ("furnace_oil", "kWh"),
        ("coal", "litre"),
        ("biomass", "litre"),
        ("natural_gas", "litre"),
        ("natural_gas", "kWh"),
    ],
)
def test_incompatible_units_rejected(fuel, source, unit):
    with pytest.raises(ValueError, match="quantity_unit"):
        run("co2_savings", {**fuel, "energy_source": source, "quantity_unit": unit})


@pytest.mark.parametrize(
    "field,value",
    [
        ("energy_source", "unknown"),
        ("energy_source", True),
        ("annual_quantity_saved", None),
        ("quantity_unit", "liters"),
        ("factor_source", " "),
        ("factor_source", 123),
        ("emission_factor_kg_co2_per_unit", -1),
    ],
)
def test_invalid_fields(fuel, field, value):
    with pytest.raises(ValueError):
        run("co2_savings", {**fuel, field: value})


@pytest.mark.parametrize("value", [True, False, "2.5", float("nan"), float("inf"), float("-inf")])
def test_strict_numeric_validation(fuel, value):
    for field in ["annual_quantity_saved", "emission_factor_kg_co2_per_unit"]:
        with pytest.raises(ValueError):
            run("co2_savings", {**fuel, field: value})


def test_incomplete_custom_grid_factor_rejected():
    base = {"energy_source": "grid_electricity", "annual_quantity_saved": 1000}
    with pytest.raises(ValueError):
        run("co2_savings", {**base, "factor_source": "Misleading replacement citation"})
    with pytest.raises(ValueError):
        run("co2_savings", {**base, "emission_factor_kg_co2_per_unit": 0.5})


def test_missing_and_unknown_fields(fuel):
    for field in ["energy_source", "annual_quantity_saved"]:
        with pytest.raises(ValueError, match="missing required inputs"):
            run("co2_savings", {key: value for key, value in fuel.items() if key != field})
    with pytest.raises(ValueError):
        run("co2_savings", {**fuel, "unknown": 1})


def test_large_finite_result_and_overflow(fuel):
    result = run(
        "co2_savings",
        {
            **fuel,
            "annual_quantity_saved": 1e308,
            "emission_factor_kg_co2_per_unit": 10,
        },
    )
    assert result.outputs["co2_savings_tonnes_per_year"] == pytest.approx(1e306)
    with pytest.raises(ValueError, match="non-finite"):
        run("co2_savings", {**fuel, "annual_quantity_saved": 1e308, "emission_factor_kg_co2_per_unit": 1e308})


def test_thousand_decimal_conversions(fuel):
    rng = Random(19)
    for _ in range(1000):
        quantity = Decimal(rng.randint(-100000000, 100000000)) / 100
        factor = Decimal(rng.randint(0, 100000)) / 10000
        expected = float(quantity * factor / 1000)
        result = run(
            "co2_savings",
            {
                **fuel,
                "annual_quantity_saved": float(quantity),
                "emission_factor_kg_co2_per_unit": float(factor),
            },
        )
        assert result.outputs["co2_savings_tonnes_per_year"] == pytest.approx(expected, rel=1e-12, abs=1e-12)


def test_serialization_schema_and_no_mutation(fuel):
    original = fuel.copy()
    result = run("co2_savings", fuel)
    assert fuel == original
    assert result.inputs == original
    assert CalcResult.model_validate_json(result.model_dump_json()) == result
    assert "CO2e" in " ".join(result.trace)
    schema = CO2Inputs.model_json_schema()
    assert set(schema["required"]) == {"energy_source", "annual_quantity_saved"}
    assert schema["additionalProperties"] is False


@pytest.mark.parametrize(
    "quantity,factor",
    [
        (1e308, 5e-324),
        (5e-324, 1e308),
        (1e308, 1e-320),
        (-1e308, 1e-320),
    ],
)
def test_subnormal_values_do_not_erase_representable_result(fuel, quantity, factor):
    result = run(
        "co2_savings",
        {
            **fuel,
            "annual_quantity_saved": quantity,
            "emission_factor_kg_co2_per_unit": factor,
        },
    )
    expected = float(Decimal.from_float(quantity) * Decimal.from_float(factor) / 1000)
    assert expected != 0
    assert result.outputs["co2_savings_tonnes_per_year"] == pytest.approx(expected, rel=1e-12, abs=0)


def test_five_thousand_wide_exponent_conversions(fuel):
    rng = Random(20261103)
    with localcontext() as context:
        context.prec = 100
        for _ in range(5000):
            quantity = ldexp(rng.uniform(-1, 1), rng.randint(-1073, 1023))
            factor = ldexp(rng.random(), rng.randint(-1073, 1023))
            expected = float(Decimal.from_float(quantity) * Decimal.from_float(factor) / 1000)
            inputs = {**fuel, "annual_quantity_saved": quantity, "emission_factor_kg_co2_per_unit": factor}
            if not isfinite(expected):
                with pytest.raises(ValueError, match="non-finite"):
                    run("co2_savings", inputs)
            else:
                result = run("co2_savings", inputs).outputs["co2_savings_tonnes_per_year"]
                assert abs(result - expected) <= 2 * ulp(expected), (quantity, factor, result, expected)


@pytest.mark.parametrize(
    "source", ["grid_electricity", "furnace_oil", "coal", "diesel", "biomass", "hard_coke", "natural_gas"]
)
def test_conditional_input_matrix(fuel, source):
    for has_unit, has_factor, has_source in product([False, True], repeat=3):
        inputs = {"energy_source": source, "annual_quantity_saved": 1000}
        if has_unit:
            inputs["quantity_unit"] = (
                "kWh" if source == "grid_electricity" else ("SCM" if source == "natural_gas" else "kg")
            )
        if has_factor:
            inputs["emission_factor_kg_co2_per_unit"] = 2.5
        if has_source:
            inputs["factor_source"] = fuel["factor_source"]
        valid = all([has_unit, has_factor, has_source]) or (
            source == "grid_electricity" and not has_factor and not has_source
        )
        if valid:
            result = run("co2_savings", inputs)
            expected = 2.5 if has_factor else 0.710
            assert result.outputs["co2_savings_tonnes_per_year"] == pytest.approx(expected)
        else:
            with pytest.raises(ValueError):
                run("co2_savings", inputs)


def test_factor_metadata_is_retained_and_input_isolated(fuel):
    result = run("co2_savings", fuel)
    fuel["factor_source"] = "Later change"
    assert result.inputs["factor_source"] != fuel["factor_source"]
    assert "Synthetic test factor" in " ".join(result.trace)


def test_output_composes_with_existing_motor():
    motor = run(
        "efficient_motor",
        {
            "rated_kw": 40,
            "load_factor_pct": 50,
            "baseline_efficiency_pct": 80,
            "target_efficiency_pct": 100,
            "operating_hours_per_year": 2000,
            "energy_rate_per_kwh": 4,
        },
    )
    co2 = run(
        "co2_savings",
        {
            "energy_source": "grid_electricity",
            "annual_quantity_saved": motor.outputs["annual_energy_savings_kwh"],
        },
    )
    assert co2.outputs["co2_savings_tonnes_per_year"] == pytest.approx(7.1)


def test_hard_coke_pit_furnace_acceptance():
    """A brass pit furnace retrofit cutting hard coke from 10,080 to 3,125 kg/yr (the Bhubaneswar brass
    cluster sample). IPCC 2006 Guidelines Vol. 2 Ch. 1: coke oven coke emits 107,000 kg CO2/TJ (Table 1.4)
    at a net calorific value of 28.2 TJ/Gg (Table 1.2), so 107,000 * 28.2 / 1e6 = 3.0174 kg CO2/kg."""
    factor = 107_000 * 28.2 / 1e6
    result = run(
        "co2_savings",
        {
            "energy_source": "hard_coke",
            "annual_quantity_saved": 10_080 - 3_125,
            "quantity_unit": "kg",
            "emission_factor_kg_co2_per_unit": factor,
            "factor_source": "IPCC 2006 Guidelines Vol. 2 Ch. 1, Tables 1.2 and 1.4, coke oven coke",
        },
    )
    assert result.outputs["co2_savings_tonnes_per_year"] == pytest.approx(6_955 * 3.0174 / 1000)
    with pytest.raises(ValueError, match="quantity_unit"):
        run(
            "co2_savings",
            {
                "energy_source": "hard_coke",
                "annual_quantity_saved": 1,
                "quantity_unit": "litre",
                "emission_factor_kg_co2_per_unit": factor,
                "factor_source": "IPCC 2006",
            },
        )


def test_natural_gas_kiln_acceptance():
    """Morbi ceramic roller-kiln WHR saves 69,620 SCM/yr natural gas (mrv-crm13); verify SCM support
    and explicit factor/source validation without assuming gas density or calorific value."""
    # Example explicit natural gas emission factor on an SCM basis (1.89 kg CO2/SCM).
    factor = 1.89
    result = run(
        "co2_savings",
        {
            "energy_source": "natural_gas",
            "annual_quantity_saved": 69_620,
            "quantity_unit": "SCM",
            "emission_factor_kg_co2_per_unit": factor,
            "factor_source": "Explicit natural gas emission factor (kg CO2/SCM)",
        },
    )
    assert result.outputs["co2_savings_tonnes_per_year"] == pytest.approx(69_620 * factor / 1000)
    with pytest.raises(ValueError, match="quantity_unit"):
        run(
            "co2_savings",
            {
                "energy_source": "natural_gas",
                "annual_quantity_saved": 1,
                "quantity_unit": "litre",
                "emission_factor_kg_co2_per_unit": factor,
                "factor_source": "Explicit factor",
            },
        )
