"""Avoidable variable diesel-generation cost versus grid energy charges."""

from typing import Annotated

from pydantic import Field

from calculators.billing.common import BillingInputs
from calculators.validation import NonNegative


class DieselInputs(BillingInputs):
    annual_kwh_to_replace: NonNegative
    diesel_litres_per_kwh: Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
    diesel_price_per_litre: NonNegative
    dg_variable_om_per_kwh: NonNegative
    grid_rate_per_kwh: NonNegative


def calculate(values: DieselInputs) -> tuple[float, float, float, list[str]]:
    diesel_rate = values.diesel_litres_per_kwh * values.diesel_price_per_litre + values.dg_variable_om_per_kwh
    before = values.annual_kwh_to_replace * diesel_rate
    after = values.annual_kwh_to_replace * values.grid_rate_per_kwh
    savings = values.annual_kwh_to_replace * (diesel_rate - values.grid_rate_per_kwh)
    return (
        before,
        after,
        savings,
        [
            "Compare avoidable DG variable cost with grid energy cost for the same delivered kWh. "
            "Assume grid availability and that the supplied DG fuel/O&M rates are actually avoidable.",
            f"dg_rate = {values.diesel_litres_per_kwh!r} litres/kWh * {values.diesel_price_per_litre!r} "
            f"currency/litre + {values.dg_variable_om_per_kwh!r} variable O&M/kWh "
            f"= {diesel_rate!r} currency/kWh",
            f"annual_kwh_to_replace = {values.annual_kwh_to_replace!r}; "
            f"grid_rate = {values.grid_rate_per_kwh!r} currency/kWh",
            f"annual_baseline_cost = {before!r}; annual_proposed_cost = {after!r}; "
            f"savings = annual_kWh * (dg_rate - grid_rate) = {savings!r} currency/year",
            "Fixed ownership, standby/idling fuel, new grid-demand charges, "
            "switching costs and reliability value "
            "are excluded. Do not interpret this as a lifecycle-cost or backup-availability recommendation.",
        ],
    )
