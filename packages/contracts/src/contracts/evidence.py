"""Cited inputs and working, shared by DPRRecord and ManualMeasure. Every number keeps the PDF page
it came from, so a calculator test or the agent can always point back at the source."""

from pydantic import BaseModel


class CitedValue(BaseModel):
    name: str
    value: float
    unit: str
    role: str = "other"  # baseline | proposed | operating | price | cost | other
    page: int
    quote: str = ""
    value_max: float | None = None  # the high end when the source prints a range


class CalcStepRecord(BaseModel):
    """One printed line of the source's working. `expression` uses CitedValue names and earlier
    step outputs; `stated_result` is what the source prints, which may not match the arithmetic."""

    output: str
    expression: str
    stated_result: float | None = None
    unit: str = ""
    page: int | None = None
