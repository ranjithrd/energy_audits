"""AuditReport: the agent's final output (Agent -> App, Evaluation)."""

from typing import Literal

from pydantic import BaseModel, Field

from contracts.calc import CalcResult
from contracts.retrieval import CaseChunk


class PrecedentRange(BaseModel):
    """What the cited precedents achieved, computed by code from the figures those cases state."""

    cases: int
    annual_savings_min: float | None = None  # rupees per year
    annual_savings_max: float | None = None
    payback_years_min: float | None = None
    payback_years_max: float | None = None


class Measure(BaseModel):
    title: str
    technology: str
    # Evaluation compares measures with DPRs by calculator family, not free-text technology.
    calculator_name: str | None = None
    description: str
    annual_savings_value: float | None = None
    annual_savings_unit: str | None = None
    investment: float | None = None
    payback_years: float | None = None
    irr: float | None = None
    co2_savings_tonnes_per_year: float | None = None
    cited_cases: list[CaseChunk] = Field(default_factory=list)
    calculation: CalcResult | None = None
    finance: CalcResult | None = None
    # Where each calculator input came from: "unit:<field>" or "case:<case id>".
    input_sources: dict[str, str] = Field(default_factory=dict)
    missing_inputs: list[str] = Field(default_factory=list)
    # calculated: every input from the unit's own data or a calculation; estimated: some inputs borrowed
    # from precedents (listed in missing_inputs to confirm); indicative: the right measure, but the unit lacks
    # the data to quantify it, so no figures (missing_inputs says what would).
    confidence: Literal["calculated", "estimated", "indicative"] | None = None
    # Set only by the web app's interactive mode: the equipment the measure acts on (measures on the same
    # equipment are alternatives, not additive), and what similar plants achieved.
    equipment: str | None = None
    precedent_range: PrecedentRange | None = None


class AuditReport(BaseModel):
    unit_name: str
    # Quantified measures ranked by annual_savings_value, then indicative ones.
    measures: list[Measure] = Field(default_factory=list)
    generated_by: str = "agent"
    # Opportunities the agent looked at but could not calculate, and why.
    notes: list[str] = Field(default_factory=list)
