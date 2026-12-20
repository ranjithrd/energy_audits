"""ManualMeasure: one energy saving measure from a BEE-SME cluster manual.
Flows from Data -> Retrieval, Agent (candidate measures for a cluster), Evaluation."""

from pydantic import BaseModel, Field

from contracts.evidence import CalcStepRecord, CitedValue


class ManualMeasure(BaseModel):
    measure_id: str
    cluster: str
    title: str
    technology: str
    calculator_name: str
    energy_source: str | None = None
    existing_system: str | None = None
    proposed_system: str | None = None
    # Manuals mix one typical unit with totals over the cluster; "cluster" figures are not per unit.
    scope: str = "unknown"  # per_unit | cluster | unknown
    units_covered: float | None = None
    # Manuals often give a range across unit sizes; the plain field is the low end, *_max the high end.
    annual_savings_inr: float | None = None
    annual_savings_inr_max: float | None = None
    investment_inr: float | None = None
    investment_inr_max: float | None = None
    payback_years: float | None = None
    payback_years_max: float | None = None
    annual_energy_savings_value: float | None = None
    annual_energy_savings_unit: str | None = None
    inputs: list[CitedValue] = Field(default_factory=list)
    calculation_steps: list[CalcStepRecord] = Field(default_factory=list)
    in_summary_table: bool = False
    source_document: str
    source_pages: list[int] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    human_verified: bool = False
