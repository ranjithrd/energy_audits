"""The measure vocabulary shared by data, agent and evaluation: the calculator families found in the
DPR coverage table, and the registered calculator that computes each.

DPRRecord.technology, ManualMeasure.technology and Measure.technology hold a family name;
calculator_name holds the registry calculator. Several families share one calculator: a VFD, a pump
and a fan are all the affinity law."""

FAMILY_CALCULATOR: dict[str, str] = {
    "efficient_motor": "efficient_motor",
    "vfd": "pump_fan_affinity",
    "pump": "pump_fan_affinity",
    "fan_blower": "pump_fan_affinity",
    "compressed_air": "compressed_air_vfd",
    "waste_heat_recovery": "waste_heat_recovery",
    "fuel_switch_gasifier": "fuel_switch",
    "biogas_methane": "fuel_switch",
    "furnace_efficiency": "boiler_combustion",
    "boiler_thermal": "boiler_combustion",
    "kiln_process_change": "specific_energy_reduction",
    "induction_furnace": "specific_energy_reduction",
    "process_equipment": "specific_energy_reduction",
    "productivity_cnc": "specific_energy_reduction",
    "monitoring_control": "percentage_saving",
    "voltage_optimisation": "percentage_saving",
    "transmission_drive": "percentage_saving",
    "fuel_handling": "percentage_saving",
    "housekeeping_management": "percentage_saving",
    "solar_renewable": "solar_water_heating",
    "refrigeration": "refrigeration_efficiency",
    "insulation": "insulation_heat_loss",
    "cogeneration_power": "captive_generation",
    "lighting": "lighting_retrofit",
    "power_factor": "bill_based_checks",
    "demand_control": "bill_based_checks",
    "dg_set": "bill_based_checks",
}
FAMILIES = sorted(FAMILY_CALCULATOR)
UNCLASSIFIED = "unclassified"
