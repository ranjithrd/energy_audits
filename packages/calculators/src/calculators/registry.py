"""The single entry point the Agent calls: run(name, inputs) -> CalcResult.

Each calculator family lives in its own module under calcs/ and registers itself
here. Add a new calculator by adding one line to _REGISTRY, not by editing run().
"""

from collections.abc import Callable
from typing import Any

from contracts import CalcResult, CalcSpec

from calculators.calcs import (
    bill_checks,
    boiler,
    co2,
    compressed_air,
    finance,
    general,
    insulation,
    measured,
    motor,
    pump_fan,
    thermal,
)

CalcFunction = Callable[[dict[str, Any]], CalcResult]
SchemaFunction = Callable[[], dict[str, Any]]

_REGISTRY: dict[str, tuple[CalcSpec, CalcFunction, SchemaFunction]] = {
    boiler.SPEC.name: (boiler.SPEC, boiler.calc, boiler.BoilerInputs.model_json_schema),
    compressed_air.SPEC.name: (
        compressed_air.SPEC,
        compressed_air.calc,
        compressed_air.CompressedAirInputs.model_json_schema,
    ),
    pump_fan.SPEC.name: (pump_fan.SPEC, pump_fan.calc, pump_fan.PumpFanInputs.model_json_schema),
    motor.SPEC.name: (motor.SPEC, motor.calc, motor.MotorInputs.model_json_schema),
    insulation.SPEC.name: (insulation.SPEC, insulation.calc, insulation.InsulationInputs.model_json_schema),
    finance.SPEC.name: (finance.SPEC, finance.calc, finance.FinanceInputs.model_json_schema),
    co2.SPEC.name: (co2.SPEC, co2.calc, co2.CO2Inputs.model_json_schema),
    bill_checks.SPEC.name: (bill_checks.SPEC, bill_checks.calc, bill_checks.REQUEST_ADAPTER.json_schema),
    # Families added from the DPR coverage table.
    thermal.WASTE_HEAT_SPEC.name: (
        thermal.WASTE_HEAT_SPEC,
        thermal.waste_heat_calc,
        thermal.WasteHeatInputs.model_json_schema,
    ),
    thermal.SOLAR_WATER_SPEC.name: (
        thermal.SOLAR_WATER_SPEC,
        thermal.solar_water_calc,
        thermal.SolarWaterInputs.model_json_schema,
    ),
    thermal.FUEL_SWITCH_SPEC.name: (
        thermal.FUEL_SWITCH_SPEC,
        thermal.fuel_switch_calc,
        thermal.FuelSwitchInputs.model_json_schema,
    ),
    general.SPECIFIC_ENERGY_SPEC.name: (
        general.SPECIFIC_ENERGY_SPEC,
        general.specific_energy_calc,
        general.SpecificEnergyInputs.model_json_schema,
    ),
    general.REFRIGERATION_SPEC.name: (
        general.REFRIGERATION_SPEC,
        general.refrigeration_calc,
        general.RefrigerationInputs.model_json_schema,
    ),
    general.CAPTIVE_GENERATION_SPEC.name: (
        general.CAPTIVE_GENERATION_SPEC,
        general.captive_generation_calc,
        general.CaptiveGenerationInputs.model_json_schema,
    ),
    general.LIGHTING_SPEC.name: (
        general.LIGHTING_SPEC,
        general.lighting_calc,
        general.LightingInputs.model_json_schema,
    ),
    general.PERCENTAGE_SAVING_SPEC.name: (
        general.PERCENTAGE_SAVING_SPEC,
        general.percentage_saving_calc,
        general.PercentageSavingInputs.model_json_schema,
    ),
    measured.CONSUMPTION_CHANGE_SPEC.name: (
        measured.CONSUMPTION_CHANGE_SPEC,
        measured.consumption_change_calc,
        measured.ConsumptionChangeInputs.model_json_schema,
    ),
    measured.RECOVERED_HEAT_SPEC.name: (
        measured.RECOVERED_HEAT_SPEC,
        measured.recovered_heat_calc,
        measured.RecoveredHeatInputs.model_json_schema,
    ),
    measured.MOTOR_INPUT_POWER_SPEC.name: (
        measured.MOTOR_INPUT_POWER_SPEC,
        measured.motor_input_power_calc,
        measured.MotorInputPowerInputs.model_json_schema,
    ),
}


def list_specs() -> list[CalcSpec]:
    return [spec for spec, _, _ in _REGISTRY.values()]


def get_input_schema(name: str) -> dict[str, Any]:
    """Return a fresh Draft 2020-12 input schema; run() still enforces business rules."""
    if name not in _REGISTRY:
        raise KeyError(f"unknown calculator: {name!r}. known: {sorted(_REGISTRY)}")
    spec, _, schema_function = _REGISTRY[name]
    schema = schema_function()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema.setdefault("description", spec.description)
    return schema


def run(name: str, inputs: dict[str, Any]) -> CalcResult:
    if name not in _REGISTRY:
        raise KeyError(f"unknown calculator: {name!r}. known: {sorted(_REGISTRY)}")
    spec, fn, _ = _REGISTRY[name]
    missing = [f.name for f in spec.input_fields if f.required and f.name not in inputs]
    if missing:
        raise ValueError(f"{name}: missing required inputs: {missing}")
    return fn(inputs)
