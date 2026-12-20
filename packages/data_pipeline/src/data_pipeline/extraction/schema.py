"""What the model returns for a DPR, with evidence on every value. `convert.to_dpr_record` turns it
into the `contracts.DPRRecord` handover."""

import re

from pydantic import BaseModel, Field, field_validator, model_validator

RUPEE_MULTIPLIERS = {"rs": 1.0, "inr": 1.0, "rupees": 1.0, "lakh": 1e5, "lakhs": 1e5, "crore": 1e7}
MONEY_FIELDS = ("investment", "annual_savings", "npv")
NUMERIC_FIELDS = (*MONEY_FIELDS, "payback_years", "irr_pct", "roi_pct", "dscr", "co2_tonnes_per_year")
ASSUMPTION_FIELDS = (
    "debt_pct",
    "equity_pct",
    "interest_pct",
    "loan_tenure_years",
    "moratorium_months",
    "om_cost",
    "om_escalation_pct",
    "depreciation_book_pct",
    "depreciation_it_pct",
    "tax_pct",
    "discount_rate_pct",
    "analysis_years",
)


class Evidence(BaseModel):
    value: float
    unit: str
    quote: str
    page: int

    def rupees(self) -> float:
        return self.value * RUPEE_MULTIPLIERS[self.unit.strip().lower()]

    def years(self) -> float:
        return self.value / 12 if self.unit.strip().lower().startswith("month") else self.value


def drop_valueless(items: object) -> object:
    """A cost or input printed as "Nil" or "-" comes back with a null value; it has no number to keep."""
    if isinstance(items, list):
        return [i for i in items if not (isinstance(i, dict) and i.get("value") is None)]
    return items


class Parameter(Evidence):
    name: str
    role: str = "other"
    # Reports often give ranges ("1530-1650 kcal/kg"); value is then the low end.
    value_max: float | None = None

    @model_validator(mode="before")
    @classmethod
    def _split_range(cls, data: object) -> object:
        # The prompt asks for low and high separately, but models sometimes return "30-40" as value.
        if isinstance(data, dict) and isinstance(data.get("value"), str):
            ends = re.fullmatch(
                r"\s*(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*", data["value"].replace(",", "")
            )
            if ends:
                data = {**data, "value": float(ends[1]), "value_max": float(ends[2])}
        return data


class CalcStep(BaseModel):
    output: str
    expression: str
    stated_result: float | None = None
    unit: str = ""
    page: int | None = None
    report_text: str = ""

    @field_validator("stated_result", mode="before")
    @classmethod
    def _number_from_text(cls, value: object) -> object:
        # Models sometimes copy the printed result with its unit ("Rs. 0.25 Lakh/ year/fan"). Only a
        # single unambiguous number is kept; anything else becomes None and check_working skips it.
        if not isinstance(value, str):
            return value
        numbers = re.findall(r"-?\d+(?:\.\d+)?", value.replace(",", ""))
        return float(numbers[0]) if len(numbers) == 1 else None


class YearRow(BaseModel):
    year: int
    total_saving: float | None = None
    om_cost: float | None = None
    interest: float | None = None
    principal: float | None = None
    book_depreciation: float | None = None
    tax: float | None = None
    pat: float | None = None
    net_cash_inflow: float | None = None
    dscr: float | None = None

    @field_validator(
        "total_saving",
        "om_cost",
        "interest",
        "principal",
        "book_depreciation",
        "tax",
        "pat",
        "net_cash_inflow",
        "dscr",
        mode="before",
    )
    @classmethod
    def _unwrap_evidence(cls, value: object) -> object:
        # Models sometimes use the evidence object here too; only the number is kept for these rows.
        return value.get("value") if isinstance(value, dict) else value


class SensitivityRow(BaseModel):
    scenario: str
    annual_savings: float | None = None
    irr_pct: float | None = None
    npv: float | None = None
    roi_pct: float | None = None
    dscr: float | None = None
    page: int | None = None

    @field_validator("annual_savings", "irr_pct", "npv", "roi_pct", "dscr", mode="before")
    @classmethod
    def _unwrap_evidence(cls, value: object) -> object:
        # Models sometimes use the evidence object here too; only the number is kept for these rows.
        return value.get("value") if isinstance(value, dict) else value


class ConflictValue(BaseModel):
    # None for a contradiction in words, such as a unit printed as "Kg" in one place and "MT" in another.
    value: float | None = None
    unit: str = ""
    page: int
    quote: str = ""

    @field_validator("value", mode="before")
    @classmethod
    def _keep_numbers_only(cls, value: object) -> object:
        if isinstance(value, str):
            try:
                return float(value.replace(",", ""))
            except ValueError:
                return None
        return value


class Conflict(BaseModel):
    field: str
    values: list[ConflictValue]


class FinancialAssumptions(BaseModel):
    debt_pct: Evidence | None = None
    equity_pct: Evidence | None = None
    interest_pct: Evidence | None = None
    loan_tenure_years: Evidence | None = None
    moratorium_months: Evidence | None = None
    om_cost: Evidence | None = None
    om_escalation_pct: Evidence | None = None
    depreciation_book_pct: Evidence | None = None
    depreciation_it_pct: Evidence | None = None
    tax_pct: Evidence | None = None
    discount_rate_pct: Evidence | None = None
    analysis_years: Evidence | None = None


class ExtractedDPR(BaseModel):
    report_number: str | None = None
    measure_title: str
    technology: str
    energy_source: str | None = None
    existing_system: str | None = None
    proposed_system: str | None = None
    investment: Evidence | None = None
    annual_savings: Evidence | None = None
    npv: Evidence | None = None
    payback_years: Evidence | None = None
    irr_pct: Evidence | None = None
    roi_pct: Evidence | None = None
    dscr: Evidence | None = None
    co2_tonnes_per_year: Evidence | None = None
    annual_energy_savings: Evidence | None = None
    parameters: list[Parameter] = Field(default_factory=list)
    calculation_steps: list[CalcStep] = Field(default_factory=list)
    cost_items: list[Parameter] = Field(default_factory=list)
    assumptions: FinancialAssumptions = Field(default_factory=FinancialAssumptions)
    yearly: list[YearRow] = Field(default_factory=list)
    sensitivity: list[SensitivityRow] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    implementation_weeks: float | None = None
    process_downtime_weeks: float | None = None
    equipment_life_years: float | None = None
    salvage_value: float | None = None
    vendors: list[str] = Field(default_factory=list)

    @field_validator(
        "implementation_weeks",
        "process_downtime_weeks",
        "equipment_life_years",
        "salvage_value",
        mode="before",
    )
    @classmethod
    def _unwrap_scalar(cls, value: object) -> object:
        # Models sometimes use the evidence object for plain numbers too.
        return value.get("value") if isinstance(value, dict) else value

    @field_validator("parameters", "cost_items", mode="before")
    @classmethod
    def _drop_valueless(cls, value: object) -> object:
        return drop_valueless(value)

    @field_validator("conflicts", mode="before")
    @classmethod
    def _wrap_single_conflict(cls, value: object) -> object:
        # Gemini returns a lone conflict as a bare object instead of a one-item list.
        return [value] if isinstance(value, dict) else value

    @field_validator("report_number", mode="before")
    @classmethod
    def _unwrap_report_number(cls, value: object) -> object:
        # Models sometimes wrap this plain string in the evidence object used by other fields.
        return value.get("value") if isinstance(value, dict) else value
