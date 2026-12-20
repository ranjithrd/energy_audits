"""DPRRecord: one worked example from a Detailed Project Report.
Flows from Data -> Retrieval, Calculators (tests), Evaluation."""

from typing import Literal

from pydantic import BaseModel, Field

from contracts.evidence import CalcStepRecord, CitedValue


class DPRRecord(BaseModel):
    dpr_id: str
    cluster: str
    technology: str
    calculator_name: str
    baseline_fields: dict[str, float | str] = {}
    formula: str
    annual_savings_value: float | None = None
    annual_savings_unit: str | None = None
    investment: float | None = None  # rupees
    payback_years: float | None = None
    irr: float | None = None  # fraction, 0.33 for 33%
    npv: float | None = None  # rupees
    co2_savings_tonnes_per_year: float | None = None
    source_document: str
    source_page: int | None = None

    measure_title: str | None = None
    energy_source: str | None = None
    roi: float | None = None  # fraction
    dscr: float | None = None
    annual_energy_savings_value: float | None = None
    annual_energy_savings_unit: str | None = None
    inputs: list[CitedValue] = Field(default_factory=list)
    calculation_steps: list[CalcStepRecord] = Field(default_factory=list)
    # "report: ..." flags mark DPR figures that do not add up on their own terms, so a calculator
    # that disagrees with them is not necessarily wrong. "extract: ..." flags mark doubtful extraction.
    flags: list[str] = Field(default_factory=list)
    human_verified: bool = False
    # This DPR's own figures arranged as the inputs of the calculator whose method matches it
    # (data_pipeline.extraction.calc_inputs), so evaluation can rerun it. mapped_calculator may differ from
    # calculator_name, the family default; both are empty when no calculator fits the DPR's method.
    mapped_calculator: str | None = None
    # mapped (calculator_inputs are set); out_of_scope (the saving is not energy); incomplete (the DPR lacks a
    # figure any method needs); no_calculator (an energy method no calculator models); None if not yet mapped.
    calculator_status: Literal["mapped", "out_of_scope", "incomplete", "no_calculator"] | None = None
    calculator_inputs: dict[str, float | str] = Field(default_factory=dict)
    calculator_inputs_note: str | None = None
