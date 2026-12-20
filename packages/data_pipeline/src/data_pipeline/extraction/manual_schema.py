"""What the model returns for a BEE-SME cluster manual, with evidence on every value. A manual lists
many measures for a whole cluster, so it is a list of measures rather than one project.
`convert.to_manual_measures` turns it into the `contracts.ManualMeasure` handover."""

import re

from pydantic import BaseModel, Field, field_validator, model_validator

from data_pipeline.extraction.schema import CalcStep, Conflict, Evidence, Parameter, drop_valueless


def _unwrap(value: object) -> object:
    # Models sometimes use the evidence object for plain values too.
    return value.get("value") if isinstance(value, dict) else value


RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:to|-|–)\s*(?:rs\.?\s*)?(\d+(?:\.\d+)?)", re.I)


class RangeEvidence(Evidence):
    """Manuals often state a measure for small to large units ("varies from Rs. 37,000 to
    Rs. 10,00,000"); value is the low end and value_max the high end."""

    value_max: float | None = None

    @model_validator(mode="after")
    def _high_end_from_quote(self) -> "RangeEvidence":
        # The model keeps the low end as instructed but has nowhere to put the high end, which the
        # quote still holds. Only a range starting at the extracted value is trusted.
        if self.value_max is None:
            text = re.sub(r"(?<=\d),(?=\d)", "", self.quote)
            text = re.sub(r"(rs\.?\s*\d+(?:\.\d+)?)\s*(?:for small units\s*)?", r"\1 ", text, flags=re.I)
            for low, high in RANGE.findall(text):
                if float(low) == self.value and float(high) > self.value:
                    self.value_max = float(high)
                    break
            else:
                ends = re.search(
                    r"from\s*(?:rs\.?\s*)?(\d+(?:\.\d+)?).*?\bto\s*(?:rs\.?\s*)?(\d+(?:\.\d+)?)", text, re.I
                )
                if ends and float(ends[1]) == self.value and float(ends[2]) > self.value:
                    self.value_max = float(ends[2])
        return self


class ManualMeasure(BaseModel):
    title: str
    technology: str
    energy_source: str | None = None
    existing_system: str | None = None
    proposed_system: str | None = None
    # Manuals mix figures for one typical unit with totals over every unit in the cluster.
    scope: str = "unknown"
    units_covered: float | None = None
    annual_savings: RangeEvidence | None = None
    investment: RangeEvidence | None = None
    payback: RangeEvidence | None = None
    annual_energy_savings: Evidence | None = None
    parameters: list[Parameter] = Field(default_factory=list)
    calculation_steps: list[CalcStep] = Field(default_factory=list)
    in_summary_table: bool = False
    pages: list[int] = Field(default_factory=list)

    @field_validator("parameters", mode="before")
    @classmethod
    def _drop_valueless(cls, value: object) -> object:
        return drop_valueless(value)

    @field_validator("units_covered", mode="before")
    @classmethod
    def _unwrap_units(cls, value: object) -> object:
        return _unwrap(value)


class ManualExtraction(BaseModel):
    cluster: str | None = None
    manual_title: str | None = None
    cluster_facts: list[Parameter] = Field(default_factory=list)
    measures: list[ManualMeasure] = Field(default_factory=list)
    total_savings: Evidence | None = None
    total_investment: Evidence | None = None
    conflicts: list[Conflict] = Field(default_factory=list)

    @field_validator("cluster_facts", mode="before")
    @classmethod
    def _drop_valueless(cls, value: object) -> object:
        return drop_valueless(value)

    @field_validator("cluster", "manual_title", mode="before")
    @classmethod
    def _unwrap_text(cls, value: object) -> object:
        return _unwrap(value)

    @field_validator("conflicts", mode="before")
    @classmethod
    def _wrap_single_conflict(cls, value: object) -> object:
        return [value] if isinstance(value, dict) else value
