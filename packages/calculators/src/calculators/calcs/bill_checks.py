"""Bill-based checks that need no site visit: power factor penalty/incentive, contract
demand right-sizing, time-of-day shifting, and diesel generator running cost vs grid."""

from math import isfinite
from typing import Any

from contracts import CalcInputField, CalcResult, CalcSpec

from calculators.billing import contract_demand, diesel, power_factor, time_of_day
from calculators.billing.requests import REQUEST_ADAPTER

_CHECKS = {
    "power_factor": power_factor.calculate,
    "contract_demand": contract_demand.calculate,
    "time_of_day": time_of_day.calculate,
    "dg_vs_grid": diesel.calculate,
}

SPEC = CalcSpec(
    name="bill_based_checks",
    description=(
        "Power factor, contract demand, time-of-day, and DG-vs-grid cost checks "
        "using explicit billing/tariff assumptions. Recommendations are in trace, not numeric outputs."
    ),
    input_fields=[
        CalcInputField(
            name="check_type",
            required=True,
            description="power_factor | contract_demand | time_of_day | dg_vs_grid",
        ),
        CalcInputField(
            name="billing_data",
            required=True,
            description="Typed check-specific fields and billing_basis citation; see billing models",
        ),
    ],
    output_fields=["annual_savings_or_penalty", "annual_baseline_cost", "annual_proposed_cost"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    request = REQUEST_ADAPTER.validate_python(inputs)
    calculate = _CHECKS[request.check_type]
    values = request.billing_data
    before, after, savings, trace = calculate(values)
    if not all(isfinite(value) for value in (before, after, savings)):
        raise ValueError("bill_based_checks: inputs produce non-finite results")
    if savings > 0:
        recommendation = "Potential saving under supplied assumptions; verify applicability before action."
    elif savings < 0:
        recommendation = "Proposed scenario increases modeled annual charges."
    else:
        recommendation = "No modeled annual charge saving."
    trace.extend(
        [
            f"billing_basis = {values.billing_basis}; "
            "caller-supplied evidence is not verified by this calculator.",
            "Positive annual_savings_or_penalty means savings; negative means added cost. "
            "Annual baseline/proposed costs cover only the modeled charges, not necessarily the whole bill.",
            f"Recommendation: {recommendation}",
        ]
    )
    return CalcResult(
        calculator_name=SPEC.name,
        inputs={"check_type": request.check_type, "billing_data": values.model_dump()},
        outputs={
            "annual_savings_or_penalty": savings,
            "annual_baseline_cost": before,
            "annual_proposed_cost": after,
        },
        trace=trace,
    )
