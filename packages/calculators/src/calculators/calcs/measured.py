"""Calculators for savings worked out from stated or measured consumption, which is how many DPRs do it:
measured kW before and after a VFD, coal in against wood in for a gasifier, wood saved less the electricity
a new dryer adds, heat recovered in kcal/hr turned into fuel, a motor's measured input power."""

from typing import Any

from contracts import CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict, model_validator

from calculators.calcs.common import check_finite, fuel_for_heat, input_fields, unit_field
from calculators.validation import AnnualHours, NonBlankString, NonNegative, Percentage

STREAMS = ("s1", "s2", "s3")


class ConsumptionChangeInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    s1_carrier: NonBlankString = unit_field(
        "text", "what is consumed: electricity, coal, wood, furnace oil, ..."
    )
    s1_unit: NonBlankString = unit_field("text", "kWh, kg, litre, tonne, Nm3, ...")
    s1_annual_before: NonNegative = unit_field("s1_unit_per_year", "consumption before the measure")
    s1_annual_after: NonNegative = unit_field(
        "s1_unit_per_year", "consumption after; 0 if the load is removed"
    )
    s1_price_per_unit: NonNegative = unit_field("currency_per_s1_unit")
    s2_carrier: NonBlankString | None = unit_field("text", "second stream, e.g. the new fuel", None)
    s2_unit: NonBlankString | None = unit_field("text", default=None)
    s2_annual_before: NonNegative | None = unit_field("s2_unit_per_year", default=None)
    s2_annual_after: NonNegative | None = unit_field("s2_unit_per_year", default=None)
    s2_price_per_unit: NonNegative | None = unit_field("currency_per_s2_unit", default=None)
    s3_carrier: NonBlankString | None = unit_field(
        "text", "third stream, e.g. electricity the new system adds", None
    )
    s3_unit: NonBlankString | None = unit_field("text", default=None)
    s3_annual_before: NonNegative | None = unit_field("s3_unit_per_year", default=None)
    s3_annual_after: NonNegative | None = unit_field("s3_unit_per_year", default=None)
    s3_price_per_unit: NonNegative | None = unit_field("currency_per_s3_unit", default=None)

    @model_validator(mode="after")
    def _whole_streams(self) -> "ConsumptionChangeInputs":
        for stream in STREAMS[1:]:
            values = [getattr(self, f"{stream}_{f}") for f in _FIELDS]
            if any(v is not None for v in values) and any(v is None for v in values):
                raise ValueError(f"{stream}: give all of {[f'{stream}_{f}' for f in _FIELDS]} or none")
        return self


_FIELDS = ("carrier", "unit", "annual_before", "annual_after", "price_per_unit")

CONSUMPTION_CHANGE_SPEC = CalcSpec(
    name="consumption_change",
    description=(
        "Savings from stated or measured consumption before and after a measure, for up to three energy "
        "streams, each at its own price: measured kW before/after a VFD or motor (as kWh/yr), a fuel switch "
        "(old fuel used before, new fuel used after), a new system that also adds electricity, or a load "
        "removed entirely (after = 0). Net saving = sum over streams of (before - after) x price."
    ),
    input_fields=input_fields(ConsumptionChangeInputs),
    output_fields=["annual_cost_savings", "annual_energy_savings_kwh"],
)


def consumption_change_calc(inputs: dict[str, Any]) -> CalcResult:
    v = ConsumptionChangeInputs.model_validate(inputs)
    trace = []
    cost = 0.0
    electricity_kwh = 0.0
    for stream in STREAMS:
        carrier = getattr(v, f"{stream}_carrier")
        if carrier is None:
            continue
        before, after = getattr(v, f"{stream}_annual_before"), getattr(v, f"{stream}_annual_after")
        price, unit = getattr(v, f"{stream}_price_per_unit"), getattr(v, f"{stream}_unit")
        saved = before - after
        stream_cost = saved * price
        cost += stream_cost
        if carrier.lower().startswith("electric") and unit.lower() == "kwh":
            electricity_kwh += saved
        trace.append(
            f"{carrier}: ({before!r} - {after!r}) {unit}/yr x {price!r} per {unit} = {stream_cost!r} per year"
        )
    trace.append(f"annual_cost_savings = sum of streams = {cost!r} (negative streams are added costs)")
    outputs = {"annual_cost_savings": cost, "annual_energy_savings_kwh": electricity_kwh}
    check_finite(CONSUMPTION_CHANGE_SPEC.name, cost, electricity_kwh)
    return CalcResult(
        calculator_name=CONSUMPTION_CHANGE_SPEC.name, inputs=v.model_dump(), outputs=outputs, trace=trace
    )


class RecoveredHeatInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heat_recovered_kcal_per_hr: NonNegative = unit_field(
        "kcal_per_hr", "useful heat recovered or loss avoided"
    )
    operating_hours_per_year: AnnualHours = unit_field("hours")
    fuel_type: NonBlankString = unit_field("text")
    fuel_calorific_value_kcal: NonNegative = unit_field("kcal_per_fuel_unit")
    heater_efficiency_pct: Percentage = unit_field(
        "%", "efficiency of the heater whose fuel the heat displaces"
    )
    fuel_cost_per_unit: NonNegative = unit_field("currency_per_fuel_unit")
    added_annual_cost: NonNegative = unit_field("currency_per_year", "running cost the measure adds", 0.0)


RECOVERED_HEAT_SPEC = CalcSpec(
    name="recovered_heat",
    description=(
        "Fuel saved by heat recovered or a heat loss avoided, when the source states the heat in kcal/hr: "
        "economisers, air preheaters, condensate and flash-steam recovery, excess-air control, furnace "
        "loss reduction. Fuel saved = heat x hours / (calorific value x heater efficiency)."
    ),
    input_fields=input_fields(RecoveredHeatInputs),
    output_fields=["annual_heat_kcal", "annual_fuel_savings", "annual_cost_savings"],
)


def recovered_heat_calc(inputs: dict[str, Any]) -> CalcResult:
    v = RecoveredHeatInputs.model_validate(inputs)
    if v.fuel_calorific_value_kcal == 0 or v.heater_efficiency_pct == 0:
        raise ValueError("recovered_heat: calorific value and heater efficiency must be above zero")
    heat = v.heat_recovered_kcal_per_hr * v.operating_hours_per_year
    fuel = fuel_for_heat(heat, v.fuel_calorific_value_kcal, v.heater_efficiency_pct)
    cost = fuel * v.fuel_cost_per_unit - v.added_annual_cost
    check_finite(RECOVERED_HEAT_SPEC.name, heat, fuel, cost)
    return CalcResult(
        calculator_name=RECOVERED_HEAT_SPEC.name,
        inputs=v.model_dump(),
        outputs={"annual_heat_kcal": heat, "annual_fuel_savings": fuel, "annual_cost_savings": cost},
        trace=[
            f"heat = {v.heat_recovered_kcal_per_hr!r} kcal/hr x {v.operating_hours_per_year!r} h "
            f"= {heat!r} kcal/yr",
            f"fuel saved = heat / ({v.fuel_calorific_value_kcal!r} kcal x "
            f"{v.heater_efficiency_pct!r}%) = {fuel!r} {v.fuel_type} units/yr",
            f"annual_cost_savings = fuel x {v.fuel_cost_per_unit!r} - added {v.added_annual_cost!r} "
            f"= {cost!r}",
        ],
    )


class MotorInputPowerInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    measured_input_kw: NonNegative = unit_field("kW", "electrical input power the existing motor draws")
    baseline_efficiency_pct: Percentage = unit_field("%")
    target_efficiency_pct: Percentage = unit_field("%")
    operating_hours_per_year: AnnualHours = unit_field("hours")
    energy_rate_per_kwh: NonNegative = unit_field("currency_per_kWh")


MOTOR_INPUT_POWER_SPEC = CalcSpec(
    name="motor_input_power",
    description=(
        "Efficient motor replacement when the existing motor's input power is measured (no load factor "
        "needed): the same shaft output at a higher efficiency draws input x old/new efficiency."
    ),
    input_fields=input_fields(MotorInputPowerInputs),
    output_fields=["annual_energy_savings_kwh", "annual_cost_savings"],
)


def motor_input_power_calc(inputs: dict[str, Any]) -> CalcResult:
    v = MotorInputPowerInputs.model_validate(inputs)
    if v.target_efficiency_pct == 0:
        raise ValueError("motor_input_power: target efficiency must be above zero")
    new_kw = v.measured_input_kw * v.baseline_efficiency_pct / v.target_efficiency_pct
    saved_kw = v.measured_input_kw - new_kw
    energy = saved_kw * v.operating_hours_per_year
    cost = energy * v.energy_rate_per_kwh
    check_finite(MOTOR_INPUT_POWER_SPEC.name, energy, cost)
    return CalcResult(
        calculator_name=MOTOR_INPUT_POWER_SPEC.name,
        inputs=v.model_dump(),
        outputs={"annual_energy_savings_kwh": energy, "annual_cost_savings": cost},
        trace=[
            f"new input = {v.measured_input_kw!r} kW x {v.baseline_efficiency_pct!r} / "
            f"{v.target_efficiency_pct!r} "
            f"= {new_kw!r} kW (same shaft output)",
            f"saved = {saved_kw!r} kW x {v.operating_hours_per_year!r} h = {energy!r} kWh/yr",
            f"annual_cost_savings = {energy!r} kWh x {v.energy_rate_per_kwh!r} = {cost!r}",
        ],
    )
