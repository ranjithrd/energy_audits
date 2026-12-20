"""Boiler combustion efficiency: fuel savings from improved combustion (O2 trim,
burner upgrade, blowdown heat recovery, etc). Target: reproduce the Pali boiler DPR
example exactly."""

from math import isfinite
from typing import Any

from contracts import CalcInputField, CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict

from calculators.validation import Efficiency, NonBlankString, NonNegative


class BoilerInputs(BaseModel):
    """Internal validation; efficiencies use the same fuel heating-value basis."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    fuel_type: NonBlankString
    annual_fuel_consumption: NonNegative
    fuel_cost_per_unit: NonNegative
    baseline_efficiency_pct: Efficiency
    target_efficiency_pct: Efficiency


SPEC = CalcSpec(
    name="boiler_combustion",
    description="Fuel and cost savings from reducing excess air / improving boiler combustion efficiency.",
    input_fields=[
        CalcInputField(name="fuel_type", required=True, description="e.g. furnace_oil, coal, biomass"),
        CalcInputField(name="annual_fuel_consumption", unit="kg_or_litre_per_year", required=True),
        CalcInputField(name="fuel_cost_per_unit", unit="currency_per_kg_or_litre", required=True),
        CalcInputField(name="baseline_efficiency_pct", unit="%", min_value=0, max_value=100, required=True),
        CalcInputField(name="target_efficiency_pct", unit="%", min_value=0, max_value=100, required=True),
    ],
    output_fields=["annual_fuel_savings", "annual_cost_savings"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    values = BoilerInputs.model_validate(inputs)
    # Fixed useful heat: baseline_fuel * baseline_eta = target_fuel * target_eta.
    # The difference form avoids cancellation when efficiencies are nearly equal.
    fraction = (values.target_efficiency_pct - values.baseline_efficiency_pct) / values.target_efficiency_pct
    fuel_saved = values.annual_fuel_consumption * fraction
    cost_saved = fuel_saved * values.fuel_cost_per_unit
    if not all(isfinite(value) for value in (fraction, fuel_saved, cost_saved)):
        raise ValueError("boiler_combustion: inputs produce non-finite results")

    return CalcResult(
        calculator_name=SPEC.name,
        inputs=values.model_dump(),
        outputs={"annual_fuel_savings": fuel_saved, "annual_cost_savings": cost_saved},
        trace=[
            "Assume constant annual useful heat, unchanged fuel and heating-value basis, "
            "and consistent fuel quantity/cost units (kg or litres).",
            f"fuel_type = {values.fuel_type}; annual_fuel_consumption = "
            f"{values.annual_fuel_consumption!r} fuel units/year; fuel_cost_per_unit = "
            f"{values.fuel_cost_per_unit!r} currency/fuel unit",
            "fuel_savings_fraction = 1 - baseline_efficiency_pct / target_efficiency_pct "
            f"= 1 - {values.baseline_efficiency_pct!r} / {values.target_efficiency_pct!r} "
            f"= {fraction!r}",
            "annual_fuel_savings = annual_fuel_consumption * fuel_savings_fraction "
            f"= {values.annual_fuel_consumption!r} * {fraction!r} "
            f"= {fuel_saved!r} fuel units/year",
            "annual_cost_savings = annual_fuel_savings * fuel_cost_per_unit "
            f"= {fuel_saved!r} * {values.fuel_cost_per_unit!r} "
            f"= {cost_saved!r} currency/year",
            "Negative savings indicate increased fuel use and cost; no improvement is assumed.",
        ],
    )
