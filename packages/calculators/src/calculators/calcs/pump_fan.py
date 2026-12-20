"""Pump/fan affinity laws: savings from VFD or impeller trimming when flow is throttled."""

from math import isfinite
from typing import Any

from contracts import CalcInputField, CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict

from calculators.validation import AnnualHours, Efficiency, NonNegative, Percentage


class PumpFanInputs(BaseModel):
    """motor_kw is actual baseline electrical input at current_flow_pct."""

    model_config = ConfigDict(extra="forbid")

    motor_kw: NonNegative
    current_flow_pct: Efficiency
    required_flow_pct: Percentage
    operating_hours_per_year: AnnualHours
    energy_rate_per_kwh: NonNegative


SPEC = CalcSpec(
    name="pump_fan_affinity",
    description=(
        "Energy savings from matching centrifugal pump or fan speed to required flow via the affinity "
        "laws. Do not use for positive-displacement, screw, or refrigeration compressors."
    ),
    input_fields=[
        CalcInputField(
            name="motor_kw",
            unit="kW",
            required=True,
            description=(
                "Actual measured baseline electrical input at current_flow_pct, not nameplate capacity"
            ),
        ),
        CalcInputField(
            name="current_flow_pct",
            unit="%",
            min_value=0,
            max_value=100,
            required=True,
            description="Current operating flow or speed (%) before installing the VFD",
        ),
        CalcInputField(
            name="required_flow_pct",
            unit="%",
            min_value=0,
            max_value=100,
            required=True,
            description=(
                "Post-VFD target flow or speed (%) required by the process; never an existing baseline "
                "part-load speed"
            ),
        ),
        CalcInputField(name="operating_hours_per_year", unit="hours", required=True),
        CalcInputField(name="energy_rate_per_kwh", unit="currency_per_kWh", required=True),
    ],
    output_fields=["annual_energy_savings_kwh", "annual_cost_savings"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    values = PumpFanInputs.model_validate(inputs)
    flow_ratio = values.required_flow_pct / values.current_flow_pct
    # Factor 1-r^3 to retain precision when the two flows are nearly equal.
    fraction = (
        (values.current_flow_pct - values.required_flow_pct)
        / values.current_flow_pct
        * (1 + flow_ratio + flow_ratio * flow_ratio)
    )
    saved_kw = values.motor_kw * fraction
    energy_saved = saved_kw * values.operating_hours_per_year
    cost_saved = energy_saved * values.energy_rate_per_kwh
    if not all(isfinite(value) for value in (flow_ratio, fraction, saved_kw, energy_saved, cost_saved)):
        raise ValueError("pump_fan_affinity: inputs produce non-finite results")

    return CalcResult(
        calculator_name=SPEC.name,
        inputs=values.model_dump(),
        outputs={"annual_energy_savings_kwh": energy_saved, "annual_cost_savings": cost_saved},
        trace=[
            "Ideal speed-change estimate: similar operating points, negligible static head, "
            "and unchanged pump/fan, motor and drive efficiencies. Not a general impeller-trimming "
            "or throttling model; verify system applicability before use.",
            f"motor_kw = {values.motor_kw!r} kW actual baseline electrical input",
            f"flow_ratio = required_flow_pct / current_flow_pct = {values.required_flow_pct!r} / "
            f"{values.current_flow_pct!r} = {flow_ratio!r}",
            f"power_savings_fraction = 1 - flow_ratio^3 = 1 - ({flow_ratio!r})^3 = {fraction!r}",
            f"saved_kw = motor_kw * power_savings_fraction = {values.motor_kw!r} * "
            f"{fraction!r} = {saved_kw!r} kW",
            f"annual_energy_savings_kwh = saved_kw * operating_hours_per_year = {saved_kw!r} * "
            f"{values.operating_hours_per_year!r} = {energy_saved!r} kWh/year",
            f"annual_cost_savings = annual_energy_savings_kwh * energy_rate_per_kwh = {energy_saved!r} * "
            f"{values.energy_rate_per_kwh!r} = {cost_saved!r} currency/year",
            "Zero required flow assumes shutdown with zero power; increased flow gives negative savings. "
            "Mechanical capacity and minimum-speed limits are not assessed.",
        ],
    )
