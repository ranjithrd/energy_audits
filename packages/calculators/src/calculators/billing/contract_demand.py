"""Scenario comparison for an explicitly flat contract-kVA monthly charge."""

from typing import Annotated

from pydantic import Field, model_validator

from calculators.billing.common import BillingInputs
from calculators.validation import NonNegative


class ContractDemandInputs(BillingInputs):
    current_contract_demand_kva: NonNegative
    proposed_contract_demand_kva: NonNegative
    minimum_required_demand_kva: NonNegative
    demand_rate_per_kva_per_month: NonNegative
    billing_months_per_year: Annotated[int, Field(strict=True, ge=1, le=12)]

    @model_validator(mode="after")
    def check_proposed_capacity(self) -> "ContractDemandInputs":
        if self.proposed_contract_demand_kva < self.minimum_required_demand_kva:
            raise ValueError("proposed demand is below minimum_required_demand_kva")
        return self


def calculate(values: ContractDemandInputs) -> tuple[float, float, float, list[str]]:
    annual_rate = values.demand_rate_per_kva_per_month * values.billing_months_per_year
    before = values.current_contract_demand_kva * annual_rate
    after = values.proposed_contract_demand_kva * annual_rate
    savings = (values.current_contract_demand_kva - values.proposed_contract_demand_kva) * annual_rate
    return (
        before,
        after,
        savings,
        [
            "Assume billed demand equals contract kVA with a flat monthly rate. "
            "Measured-demand floors, ratchets, excess-demand charges, taxes and change fees are excluded.",
            f"current/proposed demand = {values.current_contract_demand_kva!r}/"
            f"{values.proposed_contract_demand_kva!r} "
            f"kVA; caller-supplied minimum_required_demand_kva = {values.minimum_required_demand_kva!r}",
            f"annual_rate = {values.demand_rate_per_kva_per_month!r} currency/kVA/month * "
            f"{values.billing_months_per_year} explicitly supplied billed months/year = {annual_rate!r}",
            f"annual_baseline_cost = {before!r}; annual_proposed_cost = {after!r}; "
            f"savings = (current_kVA - proposed_kVA) * annual_rate = {savings!r} currency/year",
            "Minimum capacity must include verified peak, headroom and tariff constraints; "
            "the calculator checks the supplied minimum but does not derive it or authorize a demand change.",
        ],
    )
