"""Efficient motor replacement savings."""

from math import isfinite
from typing import Any

from contracts import CalcInputField, CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict

from calculators.validation import AnnualHours, Efficiency, NonNegative, Percentage


class MotorInputs(BaseModel):
    """Rated kW is shaft output; efficiencies apply at the specified load."""

    model_config = ConfigDict(extra="forbid")

    rated_kw: NonNegative
    load_factor_pct: Percentage
    baseline_efficiency_pct: Efficiency
    target_efficiency_pct: Efficiency
    operating_hours_per_year: AnnualHours
    energy_rate_per_kwh: NonNegative


SPEC = CalcSpec(
    name="efficient_motor",
    description="Energy savings from replacing a standard-efficiency motor with a high-efficiency one.",
    input_fields=[
        CalcInputField(
            name="rated_kw",
            unit="kW",
            required=True,
            description="Rated mechanical shaft output",
        ),
        CalcInputField(name="load_factor_pct", unit="%", min_value=0, max_value=100, required=True),
        CalcInputField(name="baseline_efficiency_pct", unit="%", min_value=0, max_value=100, required=True),
        CalcInputField(name="target_efficiency_pct", unit="%", min_value=0, max_value=100, required=True),
        CalcInputField(name="operating_hours_per_year", unit="hours", required=True),
        CalcInputField(name="energy_rate_per_kwh", unit="currency_per_kWh", required=True),
    ],
    output_fields=["annual_energy_savings_kwh", "annual_cost_savings"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    values = MotorInputs.model_validate(inputs)
    shaft_kw = values.rated_kw * (values.load_factor_pct / 100)
    # Difference of reciprocals, evaluated without subtracting nearly equal powers.
    savings_per_shaft_kw = (
        (values.target_efficiency_pct - values.baseline_efficiency_pct)
        / values.baseline_efficiency_pct
        / values.target_efficiency_pct
        * 100
    )
    saved_kw = shaft_kw * savings_per_shaft_kw
    energy_saved = saved_kw * values.operating_hours_per_year
    cost_saved = energy_saved * values.energy_rate_per_kwh
    intermediate_values = (shaft_kw, savings_per_shaft_kw, saved_kw, energy_saved, cost_saved)
    if not all(isfinite(value) for value in intermediate_values):
        raise ValueError("efficient_motor: inputs produce non-finite results")

    return CalcResult(
        calculator_name=SPEC.name,
        inputs=values.model_dump(),
        outputs={"annual_energy_savings_kwh": energy_saved, "annual_cost_savings": cost_saved},
        trace=[
            "Assume unchanged mechanical load and annual hours; rated_kw is shaft output, "
            "and efficiencies represent operation at the specified load.",
            f"shaft_kw = rated_kw * load_factor_pct / 100 = {values.rated_kw!r} * "
            f"{values.load_factor_pct!r} / 100 = {shaft_kw!r} kW",
            "saved_kw = shaft_kw * (100 / baseline_efficiency_pct - 100 / target_efficiency_pct) "
            f"= {shaft_kw!r} * (100 / {values.baseline_efficiency_pct!r} "
            f"- 100 / {values.target_efficiency_pct!r}) = {saved_kw!r} kW",
            f"annual_energy_savings_kwh = saved_kw * operating_hours_per_year = {saved_kw!r} * "
            f"{values.operating_hours_per_year!r} = {energy_saved!r} kWh/year",
            f"annual_cost_savings = annual_energy_savings_kwh * energy_rate_per_kwh = {energy_saved!r} * "
            f"{values.energy_rate_per_kwh!r} = {cost_saved!r} currency/year",
            "Negative savings indicate increased electricity use and cost.",
        ],
    )
