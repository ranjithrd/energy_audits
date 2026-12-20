"""Synthetic finance examples and independent discounted cash-flow checks."""

from decimal import Decimal, localcontext
from math import exp, log1p
from random import Random

import pytest
from calculators import run
from calculators.calcs.finance import FinanceInputs, _log_annuity
from contracts import CalcResult


@pytest.fixture
def inputs():
    return {
        "investment": 1000,
        "annual_savings": 600,
        "project_life_years": 2,
        "discount_rate_pct": 10,
        "annual_debt_service": 300,
    }


def test_worked_example(inputs):
    result = run("finance_metrics", inputs)
    assert result.outputs["payback_years"] == pytest.approx(5 / 3)
    assert result.outputs["npv"] == pytest.approx(5000 / 121)
    # 1000*(1+r)^2 = 600*(1+r) + 600; positive growth root.
    assert result.outputs["irr"] == pytest.approx((600 + (2760000**0.5)) / 2000 - 1)
    assert result.outputs["dscr"] == 2


@pytest.mark.parametrize("rate", [-1e-12, 0, 1e-12])
def test_annuity_continuity_at_zero_discount(rate):
    with localcontext() as context:
        context.prec = 60
        growth = 1 + Decimal(str(rate))
        expected = sum(1 / growth**t for t in range(1, 31))
    assert exp(_log_annuity(log1p(rate), 30)) == pytest.approx(float(expected), rel=1e-13)


@pytest.mark.parametrize("savings, expected", [(1200, 0.2), (1000, 0), (500, -0.5)])
def test_single_year_irr(inputs, savings, expected):
    result = run("finance_metrics", {**inputs, "project_life_years": 1, "annual_savings": savings})
    assert result.outputs["irr"] == pytest.approx(expected, abs=1e-13)


@pytest.mark.parametrize("years", [1, 5, 30, 100])
@pytest.mark.parametrize("rate", [-50, -1, 0, 1e-10, 10, 100])
def test_npv_matches_decimal_period_sum(inputs, years, rate):
    result = run("finance_metrics", {**inputs, "project_life_years": years, "discount_rate_pct": rate})
    with localcontext() as context:
        context.prec = 60
        growth = 1 + Decimal(str(rate)) / 100
        expected = -Decimal(1000) + sum(Decimal(600) / growth**t for t in range(1, years + 1))
    assert result.outputs["npv"] == pytest.approx(float(expected), rel=2e-12, abs=1e-9)


def test_irr_independent_cash_flow_residuals(inputs):
    rng = Random(42)
    for _ in range(500):
        investment = rng.randint(1000, 1000000)
        savings = rng.randint(100, 1000000)
        years = rng.randint(1, 40)
        result = run(
            "finance_metrics",
            {
                **inputs,
                "investment": investment,
                "annual_savings": savings,
                "project_life_years": years,
            },
        )
        rate = result.outputs["irr"]
        with localcontext() as context:
            context.prec = 60
            growth = 1 + Decimal(str(rate))
            pv = sum(Decimal(savings) / growth**t for t in range(1, years + 1))
        assert float(pv) == pytest.approx(investment, rel=1e-10)


@pytest.mark.parametrize("savings", [0, -100])
def test_no_positive_savings(inputs, savings):
    result = run("finance_metrics", {**inputs, "annual_savings": savings, "discount_rate_pct": 0})
    assert "payback_years" not in result.outputs
    assert "irr" not in result.outputs
    assert result.outputs["npv"] == -1000 + 2 * savings
    assert result.outputs["dscr"] == pytest.approx(savings / 300)
    assert "omitted" in " ".join(result.trace)


def test_zero_investment(inputs):
    result = run("finance_metrics", {**inputs, "investment": 0})
    assert result.outputs["payback_years"] == 0
    assert "irr" not in result.outputs


@pytest.mark.parametrize("debt", [None, 0])
def test_undefined_dscr(inputs, debt):
    result = run("finance_metrics", {**inputs, "annual_debt_service": debt})
    assert "dscr" not in result.outputs
    assert "dscr omitted" in " ".join(result.trace)


def test_absent_optional_debt(inputs):
    del inputs["annual_debt_service"]
    assert "dscr" not in run("finance_metrics", inputs).outputs


@pytest.mark.parametrize(
    "field,value",
    [
        ("investment", -1),
        ("annual_debt_service", -1),
        ("project_life_years", 0),
        ("project_life_years", -1),
        ("project_life_years", 2.5),
        ("project_life_years", 2.0),
        ("discount_rate_pct", -100),
        ("discount_rate_pct", -101),
    ],
)
def test_domain_validation(inputs, field, value):
    with pytest.raises(ValueError):
        run("finance_metrics", {**inputs, field: value})


@pytest.mark.parametrize("value", [True, False, "10", float("nan"), float("inf"), float("-inf")])
def test_invalid_types_in_all_fields(inputs, value):
    for field in inputs:
        with pytest.raises(ValueError):
            run("finance_metrics", {**inputs, field: value})


def test_missing_null_and_extra(inputs):
    for field in inputs:
        if field == "annual_debt_service":
            continue
        with pytest.raises(ValueError):
            run("finance_metrics", {**inputs, field: None})
        with pytest.raises(ValueError, match="missing required inputs"):
            run("finance_metrics", {key: value for key, value in inputs.items() if key != field})
    with pytest.raises(ValueError):
        run("finance_metrics", {**inputs, "salvage_value": 100})


@pytest.mark.parametrize(
    "overrides",
    [
        {"annual_savings": 1e308, "project_life_years": 100, "discount_rate_pct": 0},
        {"discount_rate_pct": -99.99, "project_life_years": 1000},
        {"annual_debt_service": 5e-324},
    ],
)
def test_overflow_rejected(inputs, overrides):
    with pytest.raises(ValueError):
        run("finance_metrics", {**inputs, **overrides})


def test_root_outside_float_range_is_explained(inputs):
    result = run(
        "finance_metrics",
        {
            **inputs,
            "investment": 1e100,
            "annual_savings": 1e-10,
            "project_life_years": 1,
        },
    )
    assert "irr" not in result.outputs
    assert "representable" in " ".join(result.trace)


def test_serialization_schema_trace_and_no_mutation(inputs):
    copy = inputs.copy()
    result = run("finance_metrics", inputs)
    assert inputs == copy
    assert result.inputs == inputs
    assert CalcResult.model_validate_json(result.model_dump_json()) == result
    assert "year-end" in " ".join(result.trace)
    assert "fraction" in " ".join(result.trace)
    schema = FinanceInputs.model_json_schema()
    assert schema["properties"]["project_life_years"]["type"] == "integer"
    assert schema["properties"]["discount_rate_pct"]["exclusiveMinimum"] == -100
