"""Thermal measures whose saving is fuel no longer burnt: waste heat recovery, solar water heating and
switching to a cheaper fuel. Heat is in kcal because the DPRs and manuals work in kcal throughout."""

from typing import Annotated, Any

from contracts import CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict, Field

from calculators.calcs.common import check_finite, fuel_for_heat, input_fields, unit_field
from calculators.validation import AnnualHours, Efficiency, NonBlankString, NonNegative, Percentage

FUEL_OUTPUTS = ["annual_heat_kcal", "annual_fuel_savings", "annual_cost_savings"]
DaysPerYear = Annotated[float, Field(strict=True, ge=0, le=366, allow_inf_nan=False)]


class DisplacedFuel(BaseModel):
    """The heater whose fuel the recovered or solar heat replaces."""

    model_config = ConfigDict(extra="forbid")

    fuel_type: NonBlankString = unit_field("text", "e.g. wood, coal, furnace_oil, natural_gas")
    fuel_calorific_value_kcal: NonNegative = unit_field("kcal_per_fuel_unit", "Gross calorific value")
    heater_efficiency_pct: Efficiency = unit_field("%", "Efficiency of the heater being displaced")
    fuel_cost_per_unit: NonNegative = unit_field("currency_per_fuel_unit")


def _fuel_result(name: str, values: DisplacedFuel, heat_kcal: float, heat_step: str) -> CalcResult:
    fuel = fuel_for_heat(heat_kcal, values.fuel_calorific_value_kcal, values.heater_efficiency_pct)
    cost = fuel * values.fuel_cost_per_unit
    check_finite(name, heat_kcal, fuel, cost)
    return CalcResult(
        calculator_name=name,
        inputs=values.model_dump(),
        outputs={"annual_heat_kcal": heat_kcal, "annual_fuel_savings": fuel, "annual_cost_savings": cost},
        trace=[
            heat_step,
            "annual_fuel_savings = annual_heat_kcal / (fuel_calorific_value_kcal * heater_efficiency_pct "
            "/ 100)"
            f" = {heat_kcal!r} / ({values.fuel_calorific_value_kcal!r} * {values.heater_efficiency_pct!r} "
            "/ 100)"
            f" = {fuel!r} {values.fuel_type} units/year",
            f"annual_cost_savings = annual_fuel_savings * fuel_cost_per_unit = {fuel!r} * "
            f"{values.fuel_cost_per_unit!r} = {cost!r} currency/year",
        ],
    )


class WasteHeatInputs(DisplacedFuel):
    mass_flow_kg_per_hr: NonNegative = unit_field("kg_per_hr", "Flow of the stream being heated")
    specific_heat_kcal_per_kg_c: NonNegative = unit_field(
        "kcal_per_kg_C", "1.0 for water, about 0.24 for air"
    )
    temperature_gain_c: NonNegative = unit_field("C", "Rise in that stream's temperature from recovered heat")
    operating_hours_per_year: AnnualHours = unit_field("hours")


WASTE_HEAT_SPEC = CalcSpec(
    name="waste_heat_recovery",
    description=(
        "Fuel saved by heating a stream (combustion air, feed water, charge) with recovered waste heat. "
        "Convert volumetric air flow (m3/hr) using air_density_kg_per_m3; if temperature_gain_c is absent, "
        "propose indicatively rather than borrowing an unrelated percentage saving."
    ),
    input_fields=input_fields(WasteHeatInputs),
    output_fields=FUEL_OUTPUTS,
)


def waste_heat_calc(inputs: dict[str, Any]) -> CalcResult:
    v = WasteHeatInputs.model_validate(inputs)
    heat = (
        v.mass_flow_kg_per_hr
        * v.specific_heat_kcal_per_kg_c
        * v.temperature_gain_c
        * v.operating_hours_per_year
    )
    step = (
        "annual_heat_kcal = mass_flow_kg_per_hr * specific_heat_kcal_per_kg_c * temperature_gain_c * "
        f"operating_hours_per_year = {v.mass_flow_kg_per_hr!r} * {v.specific_heat_kcal_per_kg_c!r} * "
        f"{v.temperature_gain_c!r} * {v.operating_hours_per_year!r} = {heat!r} kcal/year"
    )
    return _fuel_result(WASTE_HEAT_SPEC.name, v, heat, step)


class SolarWaterInputs(DisplacedFuel):
    litres_per_day: NonNegative = unit_field("litres_per_day", "Hot water delivered by the solar system")
    temperature_rise_c: NonNegative = unit_field("C", "Rise from supply to delivery temperature")
    days_per_year: DaysPerYear = unit_field("days", "Days of use with useful sunshine")
    solar_fraction_pct: Percentage = unit_field("%", "Share of the heat the solar system actually delivers")


SOLAR_WATER_SPEC = CalcSpec(
    name="solar_water_heating",
    description=(
        "Fuel saved when a solar water heater supplies hot water a fuel-fired heater used to make. "
        "Requires unit-stated daily hot-water demand, temperature rise and solar fraction (mark indicative "
        "when missing; solar PV or wind hybrids are outside this calculator)."
    ),
    input_fields=input_fields(SolarWaterInputs),
    output_fields=FUEL_OUTPUTS,
)


def solar_water_calc(inputs: dict[str, Any]) -> CalcResult:
    v = SolarWaterInputs.model_validate(inputs)
    # Water: 1 kcal per litre per degree C.
    heat = v.litres_per_day * v.temperature_rise_c * v.days_per_year * v.solar_fraction_pct / 100
    step = (
        "annual_heat_kcal = litres_per_day * temperature_rise_c * days_per_year * solar_fraction_pct / 100 "
        f"(1 kcal per litre per C) = {v.litres_per_day!r} * {v.temperature_rise_c!r} * {v.days_per_year!r} * "
        f"{v.solar_fraction_pct!r} / 100 = {heat!r} kcal/year"
    )
    return _fuel_result(SOLAR_WATER_SPEC.name, v, heat, step)


class FuelSwitchInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_fuel_type: NonBlankString = unit_field("text")
    annual_baseline_fuel: NonNegative = unit_field("fuel_units_per_year")
    baseline_calorific_value_kcal: NonNegative = unit_field("kcal_per_fuel_unit")
    baseline_efficiency_pct: Efficiency = unit_field("%")
    baseline_fuel_cost_per_unit: NonNegative = unit_field("currency_per_fuel_unit")
    new_fuel_type: NonBlankString = unit_field("text", "e.g. producer gas from wood, briquettes, natural gas")
    new_calorific_value_kcal: NonNegative = unit_field("kcal_per_fuel_unit")
    new_efficiency_pct: Efficiency = unit_field("%", "Efficiency of the new system, including any gasifier")
    new_fuel_cost_per_unit: NonNegative = unit_field("currency_per_fuel_unit")
    added_annual_cost: NonNegative = unit_field(
        "currency_per_year", "Extra running cost of the new system (power, labour, O&M)", default=0.0
    )


FUEL_SWITCH_SPEC = CalcSpec(
    name="fuel_switch",
    description=(
        "Cost saved by delivering the same useful heat from a cheaper fuel (gasifiers, briquettes, gas)."
    ),
    input_fields=input_fields(FuelSwitchInputs),
    output_fields=["annual_new_fuel", "annual_cost_savings"],
)


def fuel_switch_calc(inputs: dict[str, Any]) -> CalcResult:
    v = FuelSwitchInputs.model_validate(inputs)
    heat = v.annual_baseline_fuel * v.baseline_calorific_value_kcal * v.baseline_efficiency_pct / 100
    new_fuel = fuel_for_heat(heat, v.new_calorific_value_kcal, v.new_efficiency_pct)
    old_cost = v.annual_baseline_fuel * v.baseline_fuel_cost_per_unit
    new_cost = new_fuel * v.new_fuel_cost_per_unit + v.added_annual_cost
    saving = old_cost - new_cost
    check_finite(FUEL_SWITCH_SPEC.name, heat, new_fuel, saving)
    return CalcResult(
        calculator_name=FUEL_SWITCH_SPEC.name,
        inputs=v.model_dump(),
        outputs={"annual_new_fuel": new_fuel, "annual_cost_savings": saving},
        trace=[
            "Assume the same useful heat before and after the switch.",
            "useful_heat_kcal = annual_baseline_fuel * baseline_calorific_value_kcal * "
            "baseline_efficiency_pct / 100"
            f" = {v.annual_baseline_fuel!r} * {v.baseline_calorific_value_kcal!r} * "
            f"{v.baseline_efficiency_pct!r}"
            f" / 100 = {heat!r} kcal/year",
            f"annual_new_fuel = useful_heat_kcal / (new_calorific_value_kcal * new_efficiency_pct / 100) = "
            f"{heat!r} / ({v.new_calorific_value_kcal!r} * {v.new_efficiency_pct!r} / 100) = {new_fuel!r} "
            f"{v.new_fuel_type} units/year",
            f"baseline_cost = {v.annual_baseline_fuel!r} * {v.baseline_fuel_cost_per_unit!r} = {old_cost!r}",
            f"new_cost = {new_fuel!r} * {v.new_fuel_cost_per_unit!r} + {v.added_annual_cost!r} = "
            f"{new_cost!r}",
            f"annual_cost_savings = baseline_cost - new_cost = {saving!r} currency/year",
        ],
    )
