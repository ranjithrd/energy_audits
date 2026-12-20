"""Maps a unit's free-text Equipment.type onto the DPR technology vocabulary."""

from contracts import FAMILY_CALCULATOR, UnitBaseline

# The measure vocabulary is the DPR coverage table's families, each with the calculator that computes it.
TECHNOLOGY_CALCULATORS = FAMILY_CALCULATOR

# Registered calculators that support a measure rather than being one.
NON_MEASURE_CALCULATORS = {"finance_metrics", "co2_savings"}
# Methods any family can use when a source works from stated or measured consumption rather than its
# family's default formula (calculators/calcs/measured.py); no family maps to them by default.
ALTERNATIVE_CALCULATORS = {"consumption_change", "recovered_heat", "motor_input_power"}

# Equipment types as data_pipeline.units writes them, mapped to the family that usually applies.
_TYPE_TO_TECHNOLOGY = {
    "motor": "efficient_motor",
    "compressor": "compressed_air",
    "air_compressor": "compressed_air",
    "boiler": "boiler_thermal",
    "furnace": "furnace_efficiency",
    "kiln": "kiln_process_change",
    "fan": "fan_blower",
    "water_heater": "solar_renewable",
    "power_supply": "cogeneration_power",
    "thermal_system": "waste_heat_recovery",
    "process_machine": "process_equipment",
}


def equipment_technology(equipment_type: str) -> str:
    normalised = equipment_type.strip().lower().replace(" ", "_")
    return _TYPE_TO_TECHNOLOGY.get(normalised, normalised)


def equipment_technologies(unit: UnitBaseline) -> set[str]:
    return {equipment_technology(e.type) for e in unit.equipment}
