"""UnitBaseline: the facility being audited (Data -> Agent, App, Evaluation)."""

from pydantic import BaseModel, Field


class Equipment(BaseModel):
    name: str
    type: str
    nameplate_kw: float | None = None
    nameplate_capacity: float | None = None
    capacity_unit: str | None = None
    quantity: int = 1
    age_years: float | None = None
    operating_hours_per_year: float | None = None


class Tariff(BaseModel):
    utility: str
    sanctioned_demand_kva: float | None = None
    contract_demand_kva: float | None = None
    energy_rate_per_kwh: float | None = None
    demand_rate_per_kva: float | None = None
    power_factor_incentive: bool = False
    time_of_day_slabs: dict[str, float] = Field(default_factory=dict)


class SpotReading(BaseModel):
    parameter: str
    value: float
    unit: str
    equipment_name: str | None = None
    notes: str | None = None


class EnergyBill(BaseModel):
    month: str
    electricity_kwh: float | None = None
    electricity_cost: float | None = None
    diesel_liters: float | None = None
    diesel_cost: float | None = None
    other_fuel_type: str | None = None
    other_fuel_quantity: float | None = None
    other_fuel_cost: float | None = None


class UnitBaseline(BaseModel):
    unit_name: str
    sector: str
    cluster: str
    energy_bills: list[EnergyBill] = Field(default_factory=list)
    equipment: list[Equipment] = Field(default_factory=list)
    operating_hours_per_year: float | None = None
    spot_readings: list[SpotReading] = Field(default_factory=list)
    tariffs: list[Tariff] = Field(default_factory=list)
