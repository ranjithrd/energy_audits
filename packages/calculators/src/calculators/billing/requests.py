"""Discriminated bill requests shared by runtime validation and schema discovery."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from calculators.billing.contract_demand import ContractDemandInputs
from calculators.billing.diesel import DieselInputs
from calculators.billing.power_factor import PowerFactorInputs
from calculators.billing.time_of_day import TimeOfDayInputs


class BillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PowerFactorRequest(BillRequest):
    check_type: Literal["power_factor"]
    billing_data: PowerFactorInputs


class ContractDemandRequest(BillRequest):
    check_type: Literal["contract_demand"]
    billing_data: ContractDemandInputs


class TimeOfDayRequest(BillRequest):
    check_type: Literal["time_of_day"]
    billing_data: TimeOfDayInputs


class DieselRequest(BillRequest):
    check_type: Literal["dg_vs_grid"]
    billing_data: DieselInputs


REQUEST_ADAPTER = TypeAdapter(
    Annotated[
        PowerFactorRequest | ContractDemandRequest | TimeOfDayRequest | DieselRequest,
        Field(discriminator="check_type"),
    ]
)
