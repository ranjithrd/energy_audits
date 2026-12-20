"""Compressed air system savings: leak reduction, pressure reduction, VFD on the
compressor. Target: reproduce the Alwar compressor DPR example exactly."""

from math import isfinite
from typing import Annotated, Any

from contracts import CalcInputField, CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict, Field

from calculators.validation import AnnualHours, NonBlankString, NonNegative, Percentage


class CompressedAirInputs(BaseModel):
    """Savings fraction is an evidenced combined fraction of baseline electrical energy."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    compressor_kw: NonNegative
    operating_hours_per_year: AnnualHours
    load_factor_pct: Percentage
    energy_rate_per_kwh: NonNegative
    vfd_savings_fraction: Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
    savings_basis: NonBlankString
    leak_pct: Percentage | None = None
    pressure_reduction_bar: NonNegative | None = None


SPEC = CalcSpec(
    name="compressed_air_vfd",
    description=(
        "Compressed-air savings from an explicitly evidenced fraction of baseline electrical energy. "
        "Leak/pressure fields are context only; their effects must already be included in that fraction. "
        "VFDs do not eliminate 100% of unloaded running energy unless metered or stop/start verified."
    ),
    input_fields=[
        CalcInputField(
            name="compressor_kw",
            unit="kW",
            required=True,
            description="Full-load electrical input",
        ),
        CalcInputField(name="operating_hours_per_year", unit="hours", required=True),
        CalcInputField(
            name="load_factor_pct",
            unit="%",
            min_value=0,
            max_value=100,
            required=True,
            description="Average electrical input as percent of compressor_kw; not air-flow loading",
        ),
        CalcInputField(name="leak_pct", unit="%", min_value=0, max_value=100, required=False),
        CalcInputField(name="pressure_reduction_bar", unit="bar", required=False),
        CalcInputField(name="energy_rate_per_kwh", unit="currency_per_kWh", required=True),
        CalcInputField(
            name="vfd_savings_fraction",
            unit="fraction",
            min_value=0,
            max_value=1,
            required=True,
            description=(
                "Evidenced combined fraction of baseline energy (never assume 100% of unload power is "
                "removed without case/test evidence)"
            ),
        ),
        CalcInputField(
            name="savings_basis",
            required=True,
            description="DPR/source page or measured before/after basis for the combined savings fraction",
        ),
    ],
    output_fields=["annual_energy_savings_kwh", "annual_cost_savings"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    values = CompressedAirInputs.model_validate(inputs)
    average_kw = values.compressor_kw * (values.load_factor_pct / 100)
    baseline_kwh = average_kw * values.operating_hours_per_year
    saved_kwh = baseline_kwh * values.vfd_savings_fraction
    saved_cost = saved_kwh * values.energy_rate_per_kwh
    if not all(isfinite(value) for value in (average_kw, baseline_kwh, saved_kwh, saved_cost)):
        raise ValueError("compressed_air_vfd: inputs produce non-finite results")
    return CalcResult(
        calculator_name=SPEC.name,
        inputs=values.model_dump(exclude_none=True),
        outputs={"annual_energy_savings_kwh": saved_kwh, "annual_cost_savings": saved_cost},
        trace=[
            "Assume a representative annual electrical load factor and unchanged annual operating hours. "
            "Air-flow loading is not electrical loading; no compressor control curve is inferred.",
            f"average_kw = compressor_kw * load_factor_pct / 100 = {values.compressor_kw!r} * "
            f"{values.load_factor_pct!r} / 100 = {average_kw!r} kW",
            f"baseline_energy_kwh = average_kw * operating_hours_per_year = {average_kw!r} * "
            f"{values.operating_hours_per_year!r} = {baseline_kwh!r} kWh/year",
            f"vfd_savings_fraction = {values.vfd_savings_fraction!r}; savings_basis = {values.savings_basis}",
            f"annual_energy_savings_kwh = baseline_energy_kwh * vfd_savings_fraction = {baseline_kwh!r} * "
            f"{values.vfd_savings_fraction!r} = {saved_kwh!r} kWh/year",
            f"annual_cost_savings = annual_energy_savings_kwh * energy_rate_per_kwh = {saved_kwh!r} * "
            f"{values.energy_rate_per_kwh!r} = {saved_cost!r} currency/year",
            f"leak_pct = {values.leak_pct!r}%; "
            f"pressure_reduction_bar = {values.pressure_reduction_bar!r} bar. "
            "Context only: any leak/pressure savings must already be included in the supplied combined "
            "fraction; nothing is added separately. "
            "The stated evidence is caller-supplied, not verified here.",
        ],
    )
