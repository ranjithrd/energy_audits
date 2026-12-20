"""CalcSpec / CalcResult: the calculator registry contract (Calculators -> Agent)."""

from typing import Any

from pydantic import BaseModel


class CalcInputField(BaseModel):
    name: str
    unit: str | None = None
    min_value: float | None = None
    max_value: float | None = None
    required: bool = True
    description: str = ""


class CalcSpec(BaseModel):
    name: str
    description: str
    input_fields: list[CalcInputField]
    output_fields: list[str]


class CalcResult(BaseModel):
    calculator_name: str
    inputs: dict[str, Any]
    outputs: dict[str, float]
    trace: list[str]  # ordered, human-readable steps for the audit report's trace
