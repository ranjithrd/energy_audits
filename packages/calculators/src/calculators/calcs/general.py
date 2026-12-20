"""Calculators for the families the coverage table found beyond the original eight: specific energy
(machine and process replacements), refrigeration, captive generation, lighting, and a cited
percentage saving for controls whose effect the sources only state as a percentage."""

from typing import Any

from contracts import CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict

from calculators.calcs.common import check_finite, input_fields, unit_field
from calculators.validation import AnnualHours, NonBlankString, NonNegative, Percentage

SAVING_OUTPUTS = ["annual_energy_savings", "annual_cost_savings"]


def _result(spec: CalcSpec, inputs: BaseModel, energy: float, cost: float, trace: list[str]) -> CalcResult:
    check_finite(spec.name, energy, cost)
    return CalcResult(
        calculator_name=spec.name,
        inputs=inputs.model_dump(),
        outputs={spec.output_fields[0]: energy, "annual_cost_savings": cost},
        trace=trace,
    )


class SpecificEnergyInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    energy_unit: NonBlankString = unit_field("text", "kWh, kg of coal, litres of oil, ...")
    output_unit: NonBlankString = unit_field("text", "tonne, piece, batch, ...")
    baseline_energy_per_output: NonNegative = unit_field("energy_unit_per_output_unit")
    proposed_energy_per_output: NonNegative = unit_field("energy_unit_per_output_unit")
    annual_output: NonNegative = unit_field("output_units_per_year")
    energy_cost_per_unit: NonNegative = unit_field("currency_per_energy_unit")


SPECIFIC_ENERGY_SPEC = CalcSpec(
    name="specific_energy_reduction",
    description=(
        "Savings from equipment that makes the same output with less energy per unit: efficient process "
        "machines, CNC machines, induction furnaces, kiln and process changes. Requires a sourced "
        "proposed_energy_per_output; propose indicatively when missing."
    ),
    input_fields=input_fields(SpecificEnergyInputs),
    output_fields=SAVING_OUTPUTS,
)


def specific_energy_calc(inputs: dict[str, Any]) -> CalcResult:
    v = SpecificEnergyInputs.model_validate(inputs)
    per_unit = v.baseline_energy_per_output - v.proposed_energy_per_output
    energy = per_unit * v.annual_output
    cost = energy * v.energy_cost_per_unit
    return _result(
        SPECIFIC_ENERGY_SPEC,
        v,
        energy,
        cost,
        [
            f"saving_per_{v.output_unit} = {v.baseline_energy_per_output!r} - "
            f"{v.proposed_energy_per_output!r} "
            f"= {per_unit!r} {v.energy_unit}",
            f"annual_energy_savings = {per_unit!r} * annual_output {v.annual_output!r} = {energy!r} "
            f"{v.energy_unit}/year",
            f"annual_cost_savings = {energy!r} * {v.energy_cost_per_unit!r} = {cost!r} currency/year",
        ],
    )


class RefrigerationInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refrigeration_load_tr: NonNegative = unit_field("TR", "Average load actually delivered, not nameplate")
    baseline_kw_per_tr: NonNegative = unit_field("kW_per_TR")
    proposed_kw_per_tr: NonNegative = unit_field("kW_per_TR")
    operating_hours_per_year: AnnualHours = unit_field("hours")
    energy_rate_per_kwh: NonNegative = unit_field("currency_per_kWh")


REFRIGERATION_SPEC = CalcSpec(
    name="refrigeration_efficiency",
    description=(
        "Electricity saved by a more efficient refrigeration system (compressor, ice plant, chiller)."
    ),
    input_fields=input_fields(RefrigerationInputs),
    output_fields=["annual_energy_savings_kwh", "annual_cost_savings"],
)


def refrigeration_calc(inputs: dict[str, Any]) -> CalcResult:
    v = RefrigerationInputs.model_validate(inputs)
    kw = v.refrigeration_load_tr * (v.baseline_kw_per_tr - v.proposed_kw_per_tr)
    energy = kw * v.operating_hours_per_year
    cost = energy * v.energy_rate_per_kwh
    return _result(
        REFRIGERATION_SPEC,
        v,
        energy,
        cost,
        [
            f"saved_kw = refrigeration_load_tr * (baseline_kw_per_tr - proposed_kw_per_tr) = "
            f"{v.refrigeration_load_tr!r} * ({v.baseline_kw_per_tr!r} - {v.proposed_kw_per_tr!r}) = "
            f"{kw!r} kW",
            f"annual_energy_savings_kwh = {kw!r} * {v.operating_hours_per_year!r} = {energy!r} kWh/year",
            f"annual_cost_savings = {energy!r} * {v.energy_rate_per_kwh!r} = {cost!r} currency/year",
        ],
    )


class CaptiveGenerationInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    average_output_kw: NonNegative = unit_field("kW", "Average electrical output while running")
    operating_hours_per_year: AnnualHours = unit_field("hours")
    grid_tariff_per_kwh: NonNegative = unit_field("currency_per_kWh", "Cost of the grid power it replaces")
    generation_cost_per_kwh: NonNegative = unit_field("currency_per_kWh", "Fuel plus O&M per kWh generated")


CAPTIVE_GENERATION_SPEC = CalcSpec(
    name="captive_generation",
    description=(
        "Savings from generating power on site (cogeneration, gasifier or WHR power) instead of buying it."
    ),
    input_fields=input_fields(CaptiveGenerationInputs),
    output_fields=["annual_generation_kwh", "annual_cost_savings"],
)


def captive_generation_calc(inputs: dict[str, Any]) -> CalcResult:
    v = CaptiveGenerationInputs.model_validate(inputs)
    energy = v.average_output_kw * v.operating_hours_per_year
    cost = energy * (v.grid_tariff_per_kwh - v.generation_cost_per_kwh)
    return _result(
        CAPTIVE_GENERATION_SPEC,
        v,
        energy,
        cost,
        [
            f"annual_generation_kwh = {v.average_output_kw!r} * {v.operating_hours_per_year!r} = "
            f"{energy!r} kWh/year",
            f"annual_cost_savings = {energy!r} * (grid {v.grid_tariff_per_kwh!r} - generation "
            f"{v.generation_cost_per_kwh!r}) = {cost!r} currency/year",
            "Negative savings mean generating on site costs more than grid power.",
        ],
    )


class LightingInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lamp_count: NonNegative = unit_field("lamps")
    baseline_watts_per_lamp: NonNegative = unit_field("W", "Including ballast losses where known")
    proposed_watts_per_lamp: NonNegative = unit_field("W")
    operating_hours_per_year: AnnualHours = unit_field("hours")
    energy_rate_per_kwh: NonNegative = unit_field("currency_per_kWh")


LIGHTING_SPEC = CalcSpec(
    name="lighting_retrofit",
    description="Electricity saved by replacing lamps with lower-wattage ones (LED, T5, CFL).",
    input_fields=input_fields(LightingInputs),
    output_fields=["annual_energy_savings_kwh", "annual_cost_savings"],
)


def lighting_calc(inputs: dict[str, Any]) -> CalcResult:
    v = LightingInputs.model_validate(inputs)
    kw = v.lamp_count * (v.baseline_watts_per_lamp - v.proposed_watts_per_lamp) / 1000
    energy = kw * v.operating_hours_per_year
    cost = energy * v.energy_rate_per_kwh
    return _result(
        LIGHTING_SPEC,
        v,
        energy,
        cost,
        [
            f"saved_kw = {v.lamp_count!r} * ({v.baseline_watts_per_lamp!r} - "
            f"{v.proposed_watts_per_lamp!r}) / 1000"
            f" = {kw!r} kW",
            f"annual_energy_savings_kwh = {kw!r} * {v.operating_hours_per_year!r} = {energy!r} kWh/year",
            f"annual_cost_savings = {energy!r} * {v.energy_rate_per_kwh!r} = {cost!r} currency/year",
        ],
    )


class PercentageSavingInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    energy_unit: NonBlankString = unit_field("text", "kWh, kg of fuel, litres, ...")
    baseline_annual_consumption: NonNegative = unit_field(
        "energy_units_per_year", "Of the equipment affected"
    )
    saving_pct: Percentage = unit_field("%", "Fraction of that consumption the measure saves")
    energy_cost_per_unit: NonNegative = unit_field("currency_per_energy_unit")
    saving_basis: NonBlankString = unit_field(
        "text", "Where the percentage comes from: a case id, web case id or measured trial. Required."
    )


PERCENTAGE_SAVING_SPEC = CalcSpec(
    name="percentage_saving",
    description=(
        "Savings from a control or practice whose effect is only known as a percentage (oxygen trim, "
        "temperature or humidity control, VFDs quoted as % savings, housekeeping). The percentage must be "
        "cited from a matching equipment type and operating scale — never borrow across dissimilar "
        "equipment (e.g. an agitator % for fans, or a small furnace WHR % for a large kiln), and do not "
        "substitute a generic % when centrifugal VFD flow targets are simply missing."
    ),
    input_fields=input_fields(PercentageSavingInputs),
    output_fields=SAVING_OUTPUTS,
)


def percentage_saving_calc(inputs: dict[str, Any]) -> CalcResult:
    v = PercentageSavingInputs.model_validate(inputs)
    energy = v.baseline_annual_consumption * v.saving_pct / 100
    cost = energy * v.energy_cost_per_unit
    return _result(
        PERCENTAGE_SAVING_SPEC,
        v,
        energy,
        cost,
        [
            f"saving_pct {v.saving_pct!r}% is taken from: {v.saving_basis}",
            f"annual_energy_savings = {v.baseline_annual_consumption!r} * {v.saving_pct!r} / 100 = "
            f"{energy!r} "
            f"{v.energy_unit}/year",
            f"annual_cost_savings = {energy!r} * {v.energy_cost_per_unit!r} = {cost!r} currency/year",
        ],
    )
