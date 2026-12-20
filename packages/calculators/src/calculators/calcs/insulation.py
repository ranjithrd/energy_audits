"""Insulation / heat loss savings for pipes, vessels, and furnace surfaces."""

from math import isfinite, log1p
from typing import Annotated, Any, Literal

from contracts import CalcInputField, CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict, Field, model_validator

from calculators.validation import AnnualHours, Efficiency, NonNegative

Positive = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
Temperature = Annotated[float, Field(strict=True, ge=-273.15, allow_inf_nan=False)]


class InsulationInputs(BaseModel):
    """Insulation added to a bare, maintained-temperature plane or cylindrical surface."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"geometry": {"const": "cylinder"}}, "required": ["geometry"]},
                    "then": {
                        "required": ["pipe_outer_diameter_m"],
                        "properties": {"pipe_outer_diameter_m": {"type": "number", "exclusiveMinimum": 0}},
                    },
                    "else": {"properties": {"pipe_outer_diameter_m": {"type": "null"}}},
                }
            ],
        },
    )

    geometry: Literal["plane", "cylinder"]
    surface_area_m2: NonNegative
    surface_temp_c: Temperature
    ambient_temp_c: Temperature
    insulation_thickness_mm: NonNegative
    operating_hours_per_year: AnnualHours
    fuel_cost_per_unit_energy: NonNegative
    insulation_conductivity_w_mk: Positive
    surface_heat_transfer_coefficient_w_m2k: Positive
    heat_supply_efficiency_pct: Efficiency
    pipe_outer_diameter_m: Positive | None = None

    @model_validator(mode="after")
    def check_geometry_and_temperatures(self) -> "InsulationInputs":
        if self.surface_temp_c < self.ambient_temp_c:
            raise ValueError("surface_temp_c must be at least ambient_temp_c; cooling is not modeled")
        if self.geometry == "cylinder" and self.pipe_outer_diameter_m is None:
            raise ValueError("cylinder requires pipe_outer_diameter_m")
        if self.geometry == "plane" and self.pipe_outer_diameter_m is not None:
            raise ValueError("pipe_outer_diameter_m is only applicable to cylinder")
        return self


SPEC = CalcSpec(
    name="insulation_heat_loss",
    description="Steady heat-loss savings from adding insulation to a bare plane surface or straight pipe.",
    input_fields=[
        CalcInputField(name="surface_area_m2", unit="m2", required=True),
        CalcInputField(name="surface_temp_c", unit="celsius", required=True),
        CalcInputField(name="ambient_temp_c", unit="celsius", required=True),
        CalcInputField(name="insulation_thickness_mm", unit="mm", required=True),
        CalcInputField(name="operating_hours_per_year", unit="hours", required=True),
        CalcInputField(
            name="fuel_cost_per_unit_energy",
            unit="currency_per_kWh_fuel_input",
            required=True,
            description="Fuel energy price per kWh, not per kg; convert using verified calorific value first",
        ),
        CalcInputField(name="geometry", required=True, description="plane | cylinder (no end caps)"),
        CalcInputField(name="insulation_conductivity_w_mk", unit="W_per_m_K", required=True),
        CalcInputField(name="surface_heat_transfer_coefficient_w_m2k", unit="W_per_m2_K", required=True),
        CalcInputField(
            name="heat_supply_efficiency_pct",
            unit="%",
            required=True,
            min_value=0,
            max_value=100,
        ),
        CalcInputField(
            name="pipe_outer_diameter_m",
            unit="m",
            required=False,
            description="Required for cylinder",
        ),
    ],
    output_fields=["annual_heat_loss_savings", "annual_cost_savings"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    values = InsulationInputs.model_validate(inputs)
    h = values.surface_heat_transfer_coefficient_w_m2k
    k = values.insulation_conductivity_w_mk
    thickness = values.insulation_thickness_mm / 1000
    delta_t = values.surface_temp_c - values.ambient_temp_c
    try:
        bare_resistance = 1 / h
        if values.geometry == "plane":
            added_resistance = thickness / k
            resistance = added_resistance + bare_resistance
            geometry_trace = "R_after = thickness_m / conductivity + 1 / h (plane, per bare area)"
        else:
            radius = values.pipe_outer_diameter_m / 2
            outer_radius = radius + thickness
            conduction = radius * log1p(thickness / radius) / k
            resistance = conduction + (radius / outer_radius) / h
            added_resistance = conduction - (thickness / outer_radius) / h
            geometry_trace = (
                f"r = {radius!r} m; r_outer = {outer_radius!r} m; "
                "R_after = r * ln(r_outer/r) / conductivity + r/(h*r_outer) (per bare area)"
            )
        baseline_w = values.surface_area_m2 * delta_t * h
        saved_w = baseline_w * (added_resistance / resistance)
        heat_saved_kwh = (saved_w / 1000) * values.operating_hours_per_year
        fuel_saved_kwh = heat_saved_kwh / (values.heat_supply_efficiency_pct / 100)
        cost_saved = fuel_saved_kwh * values.fuel_cost_per_unit_energy
    except (OverflowError, ZeroDivisionError, ValueError) as exc:
        raise ValueError("insulation_heat_loss: inputs exceed supported numerical range") from exc
    intermediates = (
        thickness,
        delta_t,
        bare_resistance,
        resistance,
        added_resistance,
        baseline_w,
        saved_w,
        heat_saved_kwh,
        fuel_saved_kwh,
        cost_saved,
    )
    if not all(isfinite(value) for value in intermediates):
        raise ValueError("insulation_heat_loss: inputs produce non-finite results")
    return CalcResult(
        calculator_name=SPEC.name,
        inputs=values.model_dump(exclude_none=True),
        outputs={"annual_heat_loss_savings": heat_saved_kwh, "annual_cost_savings": cost_saved},
        trace=[
            "Assume steady 1D heat transfer, a bare maintained-temperature substrate, uniform conductivity "
            "and the same supplied external heat-transfer coefficient before/after. "
            "No end losses, contact resistance, thermal bridges or separate radiation model.",
            f"thickness_m = {values.insulation_thickness_mm!r} / 1000 = {thickness!r} m; "
            f"delta_T = {values.surface_temp_c!r} - {values.ambient_temp_c!r} = {delta_t!r} K",
            f"conductivity = {k!r} W/(m K); h = {h!r} W/(m2 K); bare_area = {values.surface_area_m2!r} m2",
            f"{geometry_trace}; R_before = {bare_resistance!r}, R_after = {resistance!r} m2 K/W",
            f"baseline_heat_loss = area * delta_T * h = {baseline_w!r} W; "
            f"saved_heat = baseline_heat_loss * (R_after - R_before) / R_after = {saved_w!r} W",
            f"annual_heat_loss_savings = saved_heat / 1000 * {values.operating_hours_per_year!r} "
            f"= {heat_saved_kwh!r} kWh useful heat/year",
            f"fuel_energy_savings = heat_saved_kwh / ({values.heat_supply_efficiency_pct!r}/100) "
            f"= {fuel_saved_kwh!r} kWh fuel input/year",
            f"annual_cost_savings = fuel_energy_savings * {values.fuel_cost_per_unit_energy!r} "
            f"currency/kWh fuel input = {cost_saved!r} currency/year",
            "Negative savings mean increased heat loss/cost, possible for small pipes below the "
            "critical insulation radius. Existing-insulation upgrades and cooling loads are not modeled.",
        ],
    )
