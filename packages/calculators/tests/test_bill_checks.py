"""Synthetic billing scenarios; no actual utility tariff or annualization is inferred."""

from decimal import Decimal, localcontext
from random import Random

import pytest
from calculators import run
from calculators.billing.contract_demand import ContractDemandInputs
from calculators.billing.diesel import DieselInputs
from calculators.billing.power_factor import PowerFactorInputs
from calculators.billing.time_of_day import TimeOfDayInputs
from contracts import CalcResult

CASES = {
    "power_factor": {
        "annual_eligible_charge": 100000,
        "baseline_adjustment_pct": 5,
        "proposed_adjustment_pct": -2,
    },
    "contract_demand": {
        "current_contract_demand_kva": 400,
        "proposed_contract_demand_kva": 300,
        "minimum_required_demand_kva": 250,
        "demand_rate_per_kva_per_month": 200,
        "billing_months_per_year": 12,
    },
    "time_of_day": {"annual_shiftable_kwh": 10000, "source_rate_per_kwh": 10, "destination_rate_per_kwh": 6},
    "dg_vs_grid": {
        "annual_kwh_to_replace": 10000,
        "diesel_litres_per_kwh": 0.3,
        "diesel_price_per_litre": 100,
        "dg_variable_om_per_kwh": 2,
        "grid_rate_per_kwh": 8,
    },
}


@pytest.fixture(params=list(CASES))
def case(request):
    return {
        "check_type": request.param,
        "billing_data": {**CASES[request.param], "billing_basis": "Synthetic annual test tariff/cost basis"},
    }


def test_worked_examples(case):
    expected = {
        "power_factor": (105000, 98000, 7000),
        "contract_demand": (960000, 720000, 240000),
        "time_of_day": (100000, 60000, 40000),
        "dg_vs_grid": (320000, 80000, 240000),
    }
    before, after, savings = expected[case["check_type"]]
    outputs = run("bill_based_checks", case).outputs
    assert outputs["annual_baseline_cost"] == pytest.approx(before)
    assert outputs["annual_proposed_cost"] == pytest.approx(after)
    assert outputs["annual_savings_or_penalty"] == pytest.approx(savings)


def test_neutral_and_negative_cases(case):
    field, neutral, worse = {
        "power_factor": ("proposed_adjustment_pct", 5, 10),
        "contract_demand": ("proposed_contract_demand_kva", 400, 500),
        "time_of_day": ("destination_rate_per_kwh", 10, 12),
        "dg_vs_grid": ("grid_rate_per_kwh", 32, 40),
    }[case["check_type"]]
    case["billing_data"][field] = neutral
    result = run("bill_based_checks", case)
    assert result.outputs["annual_savings_or_penalty"] == 0
    assert "No modeled" in " ".join(result.trace)
    case["billing_data"][field] = worse
    result = run("bill_based_checks", case)
    assert result.outputs["annual_savings_or_penalty"] < 0
    assert "increases" in " ".join(result.trace)


def test_zero_and_scaling(case):
    field = {
        "power_factor": "annual_eligible_charge",
        "contract_demand": "demand_rate_per_kva_per_month",
        "time_of_day": "annual_shiftable_kwh",
        "dg_vs_grid": "annual_kwh_to_replace",
    }[case["check_type"]]
    original = run("bill_based_checks", case).outputs
    value = case["billing_data"][field]
    case["billing_data"][field] = 2 * value
    doubled = run("bill_based_checks", case).outputs
    for output in original:
        assert doubled[output] == pytest.approx(2 * original[output])
    case["billing_data"][field] = 0
    assert all(value == 0 for value in run("bill_based_checks", case).outputs.values())


@pytest.mark.parametrize("value", [True, False, "10", None, float("nan"), float("inf"), float("-inf")])
def test_numeric_types(case, value):
    for field in case["billing_data"]:
        if field == "billing_basis":
            continue
        with pytest.raises(ValueError):
            run("bill_based_checks", {**case, "billing_data": {**case["billing_data"], field: value}})


@pytest.mark.parametrize("basis", [None, " ", 12, True])
def test_invalid_basis(case, basis):
    with pytest.raises(ValueError):
        run("bill_based_checks", {**case, "billing_data": {**case["billing_data"], "billing_basis": basis}})


def test_every_required_nested_field_and_unknown_inputs(case):
    data = case["billing_data"]
    for field in data:
        with pytest.raises(ValueError):
            run("bill_based_checks", {**case, "billing_data": {k: v for k, v in data.items() if k != field}})
    with pytest.raises(ValueError):
        run("bill_based_checks", {**case, "billing_data": {**data, "unknown_rate": 1}})
    with pytest.raises(ValueError):
        run("bill_based_checks", {**case, "unknown": 1})
    for field in case:
        with pytest.raises(ValueError):
            run("bill_based_checks", {k: v for k, v in case.items() if k != field})


def test_negative_domain_values(case):
    for field in case["billing_data"]:
        if field in {"billing_basis", "baseline_adjustment_pct", "proposed_adjustment_pct"}:
            continue
        with pytest.raises(ValueError):
            run("bill_based_checks", {**case, "billing_data": {**case["billing_data"], field: -1}})


@pytest.mark.parametrize("months", [0, 13, 2.5, 12.0])
def test_demand_billing_month_bounds(months):
    with pytest.raises(ValueError):
        run(
            "bill_based_checks",
            {
                "check_type": "contract_demand",
                "billing_data": {
                    **CASES["contract_demand"],
                    "billing_months_per_year": months,
                    "billing_basis": "test",
                },
            },
        )


def test_demand_rejects_inadequate_proposal():
    with pytest.raises(ValueError, match="below"):
        run(
            "bill_based_checks",
            {
                "check_type": "contract_demand",
                "billing_data": {
                    **CASES["contract_demand"],
                    "proposed_contract_demand_kva": 200,
                    "billing_basis": "test",
                },
            },
        )


def test_power_factor_adjustment_bounds():
    for field in ["baseline_adjustment_pct", "proposed_adjustment_pct"]:
        with pytest.raises(ValueError):
            run(
                "bill_based_checks",
                {
                    "check_type": "power_factor",
                    "billing_data": {**CASES["power_factor"], field: -101, "billing_basis": "test"},
                },
            )


def test_unknown_type_and_non_dictionary():
    for inputs in [
        {"check_type": "unknown", "billing_data": {}},
        {"check_type": "power_factor", "billing_data": []},
    ]:
        with pytest.raises(ValueError):
            run("bill_based_checks", inputs)


def test_overflow_is_rejected(case):
    field = {
        "power_factor": "baseline_adjustment_pct",
        "contract_demand": "demand_rate_per_kva_per_month",
        "time_of_day": "source_rate_per_kwh",
        "dg_vs_grid": "diesel_price_per_litre",
    }[case["check_type"]]
    case["billing_data"][field] = 1e308
    with pytest.raises(ValueError, match="non-finite"):
        run("bill_based_checks", case)


def test_five_hundred_decimal_cost_comparisons(case):
    rng = Random(120)
    with localcontext() as context:
        context.prec = 60
        for _ in range(500):
            amount = Decimal(rng.randint(0, 1000000)) / 10
            first = Decimal(rng.randint(0, 10000)) / 100
            second = Decimal(rng.randint(0, 10000)) / 100
            data = {"billing_basis": "Synthetic randomized annual charges"}
            if case["check_type"] == "power_factor":
                first, second = first - 50, second - 50
                data.update(
                    annual_eligible_charge=float(amount),
                    baseline_adjustment_pct=float(first),
                    proposed_adjustment_pct=float(second),
                )
                before, after = amount * (1 + first / 100), amount * (1 + second / 100)
            elif case["check_type"] == "contract_demand":
                rate = Decimal(rng.randint(0, 1000))
                months = rng.randint(1, 12)
                data.update(
                    current_contract_demand_kva=float(first),
                    proposed_contract_demand_kva=float(second),
                    minimum_required_demand_kva=0,
                    demand_rate_per_kva_per_month=float(rate),
                    billing_months_per_year=months,
                )
                before, after = first * rate * months, second * rate * months
            elif case["check_type"] == "time_of_day":
                data.update(
                    annual_shiftable_kwh=float(amount),
                    source_rate_per_kwh=float(first),
                    destination_rate_per_kwh=float(second),
                )
                before, after = amount * first, amount * second
            else:
                litres = Decimal(rng.randint(1, 100)) / 100
                data.update(
                    annual_kwh_to_replace=float(amount),
                    diesel_litres_per_kwh=float(litres),
                    diesel_price_per_litre=float(first),
                    dg_variable_om_per_kwh=2,
                    grid_rate_per_kwh=float(second),
                )
                before, after = amount * (litres * first + 2), amount * second
            outputs = run("bill_based_checks", {**case, "billing_data": data}).outputs
            assert outputs["annual_baseline_cost"] == pytest.approx(float(before), rel=1e-12, abs=1e-8)
            assert outputs["annual_proposed_cost"] == pytest.approx(float(after), rel=1e-12, abs=1e-8)
            assert outputs["annual_savings_or_penalty"] == pytest.approx(
                float(before - after),
                rel=1e-10,
                abs=1e-8,
            )


def test_serialization_trace_and_no_mutation(case):
    original_data = case["billing_data"].copy()
    result = run("bill_based_checks", case)
    assert result.inputs == case
    assert case["billing_data"] == original_data
    assert CalcResult.model_validate_json(result.model_dump_json()) == result
    assert "Recommendation:" in " ".join(result.trace)
    assert "not verified" in " ".join(result.trace)
    assert "recommendation" not in result.outputs
    model = {
        "power_factor": PowerFactorInputs,
        "contract_demand": ContractDemandInputs,
        "time_of_day": TimeOfDayInputs,
        "dg_vs_grid": DieselInputs,
    }[case["check_type"]]
    schema = model.model_json_schema()
    assert set(schema["required"]) == set(original_data)
    assert schema["additionalProperties"] is False


def test_zero_diesel_consumption_is_rejected():
    with pytest.raises(ValueError):
        run(
            "bill_based_checks",
            {
                "check_type": "dg_vs_grid",
                "billing_data": {**CASES["dg_vs_grid"], "diesel_litres_per_kwh": 0, "billing_basis": "test"},
            },
        )


def test_full_incentive_and_exact_minimum_capacity():
    result = run(
        "bill_based_checks",
        {
            "check_type": "power_factor",
            "billing_data": {
                **CASES["power_factor"],
                "proposed_adjustment_pct": -100,
                "billing_basis": "test",
            },
        },
    )
    assert result.outputs["annual_proposed_cost"] == 0
    result = run(
        "bill_based_checks",
        {
            "check_type": "contract_demand",
            "billing_data": {
                **CASES["contract_demand"],
                "proposed_contract_demand_kva": 250,
                "billing_months_per_year": 1,
                "billing_basis": "Explicit seasonal annual billing assumption",
            },
        },
    )
    assert result.outputs["annual_proposed_cost"] == 50000
