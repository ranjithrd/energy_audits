"""Helpers shared by the calculators added for the DPR coverage table: spec fields generated from the
input model (so the two cannot drift apart) and the heat-to-fuel conversion the thermal ones share."""

from math import isfinite
from typing import Any

from contracts import CalcInputField
from pydantic import BaseModel, Field


def unit_field(unit: str, description: str = "", default: Any = ...) -> Any:
    return Field(default, description=description, json_schema_extra={"unit": unit})


def input_fields(model: type[BaseModel]) -> list[CalcInputField]:
    """CalcSpec fields from a pydantic input model. Units and bounds come from each field's
    json_schema_extra ("unit") and its ge/le constraints."""
    fields = []
    schema = model.model_json_schema()["properties"]
    for name, info in model.model_fields.items():
        prop = schema[name]
        options = prop.get("anyOf", [prop])
        bounds = next((o for o in options if "minimum" in o or "maximum" in o), {})
        fields.append(
            CalcInputField(
                name=name,
                unit=(info.json_schema_extra or {}).get("unit"),
                min_value=bounds.get("minimum", bounds.get("exclusiveMinimum")),
                max_value=bounds.get("maximum"),
                required=info.is_required(),
                description=info.description or "",
            )
        )
    return fields


def fuel_for_heat(heat_kcal: float, calorific_value_kcal: float, efficiency_pct: float) -> float:
    """Fuel units a heater burns to deliver heat_kcal of useful heat."""
    return heat_kcal / (calorific_value_kcal * efficiency_pct / 100)


def check_finite(name: str, *values: float) -> None:
    if not all(isfinite(v) for v in values):
        raise ValueError(f"{name}: inputs produce non-finite results")
