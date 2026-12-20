"""Energy-charge comparison for explicit annual energy shifted between two rates."""

from calculators.billing.common import BillingInputs
from calculators.validation import NonNegative


class TimeOfDayInputs(BillingInputs):
    annual_shiftable_kwh: NonNegative
    source_rate_per_kwh: NonNegative
    destination_rate_per_kwh: NonNegative


def calculate(values: TimeOfDayInputs) -> tuple[float, float, float, list[str]]:
    before = values.annual_shiftable_kwh * values.source_rate_per_kwh
    after = values.annual_shiftable_kwh * values.destination_rate_per_kwh
    savings = values.annual_shiftable_kwh * (values.source_rate_per_kwh - values.destination_rate_per_kwh)
    return (
        before,
        after,
        savings,
        [
            "Assume the supplied annual kWh can actually be shifted with unchanged total energy. "
            "This compares only the shifted portion's energy charges; "
            "demand effects, losses and storage costs excluded.",
            f"annual_shiftable_kwh = {values.annual_shiftable_kwh!r}; source/destination rates = "
            f"{values.source_rate_per_kwh!r}/{values.destination_rate_per_kwh!r} currency/kWh",
            f"annual_baseline_cost = {before!r}; annual_proposed_cost = {after!r}; "
            f"savings = annual_kWh * (source_rate - destination_rate) = {savings!r} currency/year",
            "No annualization or schedule feasibility is inferred from monthly sample bills.",
        ],
    )
