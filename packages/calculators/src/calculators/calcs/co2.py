"""CO2 savings from an energy or fuel saving, using grid/fuel emission factors."""

from math import frexp, ldexp
from typing import Annotated, Any, Literal

from contracts import CalcInputField, CalcResult, CalcSpec
from pydantic import BaseModel, ConfigDict, Field, model_validator

from calculators.validation import NonBlankString, NonNegative

CEA_FACTOR = 0.710
CEA_SOURCE = (
    "CEA CO2 Baseline Database v21.0, November 2025, Table S, FY 2024-25 "
    "Indian grid weighted average including RES/captive injection, adjusted for cross-border transfers; "
    "https://cea.nic.in/wp-content/uploads/baseline/2025/12/User_Guide_V_21.0.pdf"
)
Source = Literal["grid_electricity", "furnace_oil", "coal", "diesel", "biomass", "hard_coke", "natural_gas"]
SOURCE_UNITS = {
    "grid_electricity": ["kWh"],
    "furnace_oil": ["kg", "litre"],
    "coal": ["kg"],
    "diesel": ["kg", "litre"],
    "biomass": ["kg"],
    # Foundry and brass-melting clusters fire pit furnaces on hard (metallurgical) coke.
    "hard_coke": ["kg"],
    # Ceramic and textile kilns/boilers fire natural gas metered by volume (SCM) or mass (kg).
    "natural_gas": ["SCM", "kg"],
}


class CO2Inputs(BaseModel):
    """Factors are kg CO2 per matching input unit, never kg CO2e."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"energy_source": {"const": source}}, "required": ["energy_source"]},
                    "then": {
                        "properties": {
                            "quantity_unit": {
                                "enum": units + ([None] if source == "grid_electricity" else []),
                            }
                        }
                    },
                }
                for source, units in SOURCE_UNITS.items()
            ],
            "anyOf": [
                {
                    "properties": {
                        "energy_source": {"const": "grid_electricity"},
                        "emission_factor_kg_co2_per_unit": {"type": "null"},
                        "factor_source": {"type": "null"},
                    }
                },
                {
                    "required": ["quantity_unit", "emission_factor_kg_co2_per_unit", "factor_source"],
                    "properties": {
                        "quantity_unit": {"type": "string"},
                        "emission_factor_kg_co2_per_unit": {"type": "number", "minimum": 0},
                        "factor_source": {"type": "string", "minLength": 1},
                    },
                },
            ],
        },
    )

    energy_source: Source
    annual_quantity_saved: Annotated[float, Field(strict=True, allow_inf_nan=False)]
    quantity_unit: Literal["kWh", "kg", "litre", "SCM"] | None = None
    emission_factor_kg_co2_per_unit: NonNegative | None = None
    factor_source: NonBlankString | None = None

    @model_validator(mode="after")
    def check_factor_and_units(self) -> "CO2Inputs":
        if self.quantity_unit is not None and self.quantity_unit not in SOURCE_UNITS[self.energy_source]:
            raise ValueError(
                f"{self.energy_source}: quantity_unit must be one of "
                f"{sorted(SOURCE_UNITS[self.energy_source])}"
            )
        if self.energy_source != "grid_electricity" or self.emission_factor_kg_co2_per_unit is not None:
            if any(
                value is None
                for value in (
                    self.quantity_unit,
                    self.emission_factor_kg_co2_per_unit,
                    self.factor_source,
                )
            ):
                raise ValueError(
                    "fuel/custom factors require quantity_unit, "
                    "emission_factor_kg_co2_per_unit and factor_source"
                )
        elif self.factor_source is not None:
            raise ValueError("factor_source requires an explicit emission_factor_kg_co2_per_unit")
        return self


SPEC = CalcSpec(
    name="co2_savings",
    description="Converts an energy or fuel saving into avoided CO2 emissions per year.",
    input_fields=[
        CalcInputField(
            name="energy_source",
            required=True,
            description="grid_electricity | furnace_oil | coal | diesel | biomass | hard_coke | natural_gas",
        ),
        CalcInputField(
            name="annual_quantity_saved",
            required=True,
            description="Signed annual quantity; kWh for grid, explicitly supplied kg/litre/SCM for fuels",
        ),
        CalcInputField(
            name="quantity_unit",
            required=False,
            description="kWh | kg | litre | SCM; required for fuels/custom factors",
        ),
        CalcInputField(
            name="emission_factor_kg_co2_per_unit",
            required=False,
            min_value=0,
            description="kg CO2 per quantity_unit; required for fuels; default grid factor CEA v21 FY2024-25",
        ),
        CalcInputField(
            name="factor_source",
            required=False,
            description="Citation/version/year/basis for explicit factor",
        ),
    ],
    output_fields=["co2_savings_tonnes_per_year"],
)


def calc(inputs: dict[str, Any]) -> CalcResult:
    values = CO2Inputs.model_validate(inputs)
    unit = values.quantity_unit or "kWh"
    factor = values.emission_factor_kg_co2_per_unit
    source = values.factor_source
    if factor is None:
        factor, source = CEA_FACTOR, CEA_SOURCE
    # Scale bounded mantissas, then restore exponents to avoid premature under/overflow.
    quantity_mantissa, quantity_exponent = frexp(values.annual_quantity_saved)
    factor_mantissa, factor_exponent = frexp(factor)
    try:
        tonnes = ldexp(quantity_mantissa * factor_mantissa / 1000, quantity_exponent + factor_exponent)
    except OverflowError as exc:
        raise ValueError("co2_savings: inputs produce non-finite results") from exc
    resolved = values.model_dump(exclude_none=True)
    resolved.update(quantity_unit=unit, emission_factor_kg_co2_per_unit=factor, factor_source=source)
    trace = [
        f"energy_source = {values.energy_source}; annual_quantity_saved = "
        f"{values.annual_quantity_saved!r} {unit}/year",
        f"emission_factor = {factor!r} kg CO2/{unit}; source = {source}",
        "co2_savings_tonnes_per_year = annual_quantity_saved * emission_factor_kg_co2_per_unit / 1000 "
        f"= {values.annual_quantity_saved!r} * {factor!r} / 1000 = {tonnes!r} tonnes CO2/year",
        "CO2 only, not CO2e or lifecycle emissions. Factor applicability is the caller's responsibility; "
        "negative savings indicate increased emissions. No density or heating value is inferred.",
    ]
    if values.energy_source == "biomass":
        trace.append(
            "Biomass result is direct biogenic combustion CO2, reported separately; "
            "it is not a fossil-emissions reduction or a claim of carbon neutrality."
        )
    return CalcResult(
        calculator_name=SPEC.name,
        inputs=resolved,
        outputs={"co2_savings_tonnes_per_year": tonnes},
        trace=trace,
    )
