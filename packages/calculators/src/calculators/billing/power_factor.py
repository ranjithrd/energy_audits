"""Penalty/incentive comparison with explicit tariff adjustment percentages."""

from typing import Annotated

from pydantic import Field

from calculators.billing.common import BillingInputs
from calculators.validation import NonNegative

Adjustment = Annotated[float, Field(strict=True, ge=-100, allow_inf_nan=False)]


class PowerFactorInputs(BillingInputs):
    annual_eligible_charge: NonNegative
    baseline_adjustment_pct: Adjustment
    proposed_adjustment_pct: Adjustment


def calculate(values: PowerFactorInputs) -> tuple[float, float, float, list[str]]:
    base = values.annual_eligible_charge
    before = base * (1 + values.baseline_adjustment_pct / 100)
    after = base * (1 + values.proposed_adjustment_pct / 100)
    savings = base * ((values.baseline_adjustment_pct - values.proposed_adjustment_pct) / 100)
    return (
        before,
        after,
        savings,
        [
            "Power-factor charge scenario: positive adjustment is a penalty, negative is an incentive. "
            "Rates must come from the applicable tariff; no power-factor-to-penalty rule is inferred.",
            f"annual_eligible_charge = {base!r} currency/year; "
            f"baseline_adjustment_pct = {values.baseline_adjustment_pct!r}; "
            f"proposed_adjustment_pct = {values.proposed_adjustment_pct!r}",
            f"baseline_charge = eligible_charge * (1 + baseline_adjustment_pct/100) "
            f"= {before!r} currency/year",
            f"proposed_charge = eligible_charge * (1 + proposed_adjustment_pct/100) "
            f"= {after!r} currency/year",
            f"savings = eligible_charge * (baseline_adjustment_pct - proposed_adjustment_pct)/100 "
            f"= {savings!r} currency/year; no electricity kWh reduction or "
            "correction investment is inferred.",
        ],
    )
