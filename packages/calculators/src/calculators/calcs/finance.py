"""Finance: payback, NPV, IRR, DSCR — shared by every other calculator's economics."""

from math import exp, expm1, isfinite, log, log1p, nextafter
from sys import float_info
from typing import Annotated, Any

from contracts import CalcInputField, CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict, Field

from calculators.validation import NonNegative


class FinanceInputs(BaseModel):
    """Flat net savings at year-end, with investment at time zero."""

    model_config = ConfigDict(extra="forbid")

    investment: NonNegative
    annual_savings: Annotated[float, Field(strict=True, allow_inf_nan=False)]
    project_life_years: Annotated[int, Field(strict=True, gt=0)]
    discount_rate_pct: Annotated[float, Field(strict=True, gt=-100, allow_inf_nan=False)]
    annual_debt_service: NonNegative | None = None


def _log_annuity(growth: float, years: int) -> float:
    """Log of sum(exp(-t * growth)), t=1..years, without forming huge powers."""
    if growth == 0:
        return log(years)
    if growth > 0:
        return log(-expm1(-years * growth)) - growth - log(-expm1(-growth))
    return -years * growth + log(-expm1(years * growth)) - log(-expm1(growth))


def _irr(investment: float, savings: float, years: int) -> float | None:
    # Positive investment and positive flat inflows have one root for rate > -1.
    target = log(investment) - log(savings)
    lower = log1p(nextafter(-1.0, 0.0))
    upper = log(float_info.max)
    if not _log_annuity(upper, years) <= target <= _log_annuity(lower, years):
        return None
    for _ in range(200):
        midpoint = (lower + upper) / 2
        if _log_annuity(midpoint, years) > target:
            lower = midpoint
        else:
            upper = midpoint
    result = expm1((lower + upper) / 2)
    return result if isfinite(result) and result > -1 else None


SPEC = CalcSpec(
    name="finance_metrics",
    description=(
        "Flat year-end net savings: simple payback, NPV, fractional IRR and savings-based DSCR. "
        "Unavailable metrics are omitted with an explanation in trace."
    ),
    input_fields=[
        CalcInputField(name="investment", unit="currency", required=True),
        CalcInputField(name="annual_savings", unit="currency_per_year", required=True),
        CalcInputField(name="project_life_years", unit="years", required=True),
        CalcInputField(name="discount_rate_pct", unit="%", required=True),
        CalcInputField(name="annual_debt_service", unit="currency_per_year", required=False),
    ],
    output_fields=["payback_years", "npv", "irr", "dscr"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    values = FinanceInputs.model_validate(inputs)
    trace = [
        "Assume investment at time zero and constant net annual savings at each year-end; "
        "no escalation, salvage, taxes, or separate financing cash flows are modeled.",
        f"investment = {values.investment!r} currency; annual_savings = {values.annual_savings!r} "
        f"currency/year; project_life_years = {values.project_life_years}; "
        f"discount_rate_pct = {values.discount_rate_pct!r}%",
    ]
    outputs: dict[str, float] = {}
    try:
        growth = log1p(values.discount_rate_pct / 100)
        if values.annual_savings == 0:
            present_value = 0.0
        elif growth == 0:
            present_value = values.annual_savings * values.project_life_years
        else:
            magnitude = exp(log(abs(values.annual_savings)) + _log_annuity(growth, values.project_life_years))
            present_value = magnitude if values.annual_savings > 0 else -magnitude
        outputs["npv"] = present_value - values.investment
        trace.append(
            "npv = -investment + sum(annual_savings / (1 + discount_rate_pct/100)^t, "
            f"t=1..project_life_years) = {present_value!r} - {values.investment!r} "
            f"= {outputs['npv']!r} currency"
        )
        if values.annual_savings > 0:
            outputs["payback_years"] = values.investment / values.annual_savings
            trace.append(
                f"payback_years = investment / annual_savings = {values.investment!r} / "
                f"{values.annual_savings!r} = {outputs['payback_years']!r} years; "
                "simple payback may exceed project life"
            )
        else:
            trace.append("payback_years omitted: annual_savings must be positive for finite simple payback.")
        if values.investment > 0 and values.annual_savings > 0:
            irr = _irr(values.investment, values.annual_savings, values.project_life_years)
            if irr is not None:
                outputs["irr"] = irr
                trace.append(f"irr solves npv(rate) = 0: {irr!r} as a fraction, not a percentage.")
            else:
                trace.append("irr omitted: root is outside representable finite rates greater than -1.")
        else:
            trace.append("irr omitted: requires positive investment and positive annual inflows.")
        if values.annual_debt_service is not None and values.annual_debt_service > 0:
            outputs["dscr"] = values.annual_savings / values.annual_debt_service
            trace.append(
                f"dscr = annual_savings / annual_debt_service = {values.annual_savings!r} / "
                f"{values.annual_debt_service!r} = {outputs['dscr']!r}; "
                "net savings are a proxy for cash available for debt service"
            )
        else:
            trace.append("dscr omitted: no positive annual_debt_service supplied.")
    except (OverflowError, ValueError) as exc:
        raise ValueError("finance_metrics: inputs exceed supported numerical range") from exc
    if not all(isfinite(value) for value in outputs.values()):
        raise ValueError("finance_metrics: inputs produce non-finite results")
    return CalcResult(
        calculator_name=SPEC.name,
        inputs=values.model_dump(exclude_none=True),
        outputs=outputs,
        trace=trace,
    )
