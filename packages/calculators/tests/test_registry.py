import pytest
from calculators import list_specs, run


def test_list_specs_includes_every_family():
    names = {spec.name for spec in list_specs()}
    assert names == {
        "boiler_combustion",
        "compressed_air_vfd",
        "pump_fan_affinity",
        "efficient_motor",
        "insulation_heat_loss",
        "finance_metrics",
        "co2_savings",
        "bill_based_checks",
        "waste_heat_recovery",
        "solar_water_heating",
        "fuel_switch",
        "specific_energy_reduction",
        "refrigeration_efficiency",
        "captive_generation",
        "lighting_retrofit",
        "percentage_saving",
        "consumption_change",
        "recovered_heat",
        "motor_input_power",
    }


def test_run_rejects_unknown_calculator():
    with pytest.raises(KeyError):
        run("not_a_real_calculator", {})


def test_run_rejects_missing_required_inputs():
    with pytest.raises(ValueError, match="missing required inputs"):
        run("finance_metrics", {})
