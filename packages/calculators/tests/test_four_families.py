"""One real-DPR regression test per family from Workstream B (B1/B2/B4):
waste_heat_recovery, process_equipment, solar_renewable, and vfd, plus spec guard checks."""

import pytest
from calculators import list_specs, run


def test_waste_heat_recovery_orissa_economizer_dpr_accuracy():
    """Orissa 100 TPD sponge-iron kiln ore-preheating economizer DPR:
    7.5 TPH (7,500 kg/h) iron ore (Cp 0.22 kcal/kg C) preheated 30 -> 700 C over 8,400 h/yr,
    displacing 3,000 kcal/kg coal at Rs 3/kg (Rs 3,000/t). DPR reports 3,095 t/yr and Rs 92.86 lakh/yr."""
    result = run(
        "waste_heat_recovery",
        {
            "fuel_type": "coal",
            "fuel_calorific_value_kcal": 3000.0,
            "heater_efficiency_pct": 100.0,
            "fuel_cost_per_unit": 3.0,
            "mass_flow_kg_per_hr": 7500.0,
            "specific_heat_kcal_per_kg_c": 0.22,
            "temperature_gain_c": 700.0 - 30.0,
            "operating_hours_per_year": 8400.0,
        },
    )
    assert result.outputs["annual_fuel_savings"] == pytest.approx(3_095_400.0, rel=1e-6)
    assert result.outputs["annual_cost_savings"] == pytest.approx(9_286_000.0, rel=0.01)


def test_process_equipment_ahmedabad_agitator_dpr_accuracy():
    """Ahmedabad chemical cluster high-efficiency agitator DPR (ah-6000):
    replaces 8.5 kW x 3,600 h/yr (30,600 kWh/yr) on 2,100 kL/yr mixture with 44.76 kWh/6,000 L
    specific energy at Rs 5.4/kWh. DPR reports Rs 81,000/yr."""
    result = run(
        "specific_energy_reduction",
        {
            "energy_unit": "kWh",
            "output_unit": "litre",
            "baseline_energy_per_output": 30_600.0 / 2_100_000.0,
            "proposed_energy_per_output": 44.76 / 6000.0,
            "annual_output": 2_100_000.0,
            "energy_cost_per_unit": 5.4,
        },
    )
    assert result.outputs["annual_cost_savings"] == pytest.approx(81_000.0, rel=0.01)


def test_solar_renewable_gujarat_dairy_swh_dpr_accuracy():
    """Gujarat dairy 10,000 LPD solar water heater DPR:
    heats 10,000 L/day from 27 C to 70 C (+43 C) over 300 days/yr, displacing 10,500 kcal/kg furnace oil
    at 65% boiler efficiency and Rs 30/kg. DPR reports 18,900 kg/yr and Rs 5.67 lakh/yr."""
    result = run(
        "solar_water_heating",
        {
            "fuel_type": "furnace_oil",
            "fuel_calorific_value_kcal": 10_500.0,
            "heater_efficiency_pct": 65.0,
            "fuel_cost_per_unit": 30.0,
            "litres_per_day": 10_000.0,
            "temperature_rise_c": 70.0 - 27.0,
            "days_per_year": 300.0,
            "solar_fraction_pct": 100.0,
        },
    )
    assert result.outputs["annual_fuel_savings"] == pytest.approx(18_900.0, rel=0.01)
    assert result.outputs["annual_cost_savings"] == pytest.approx(567_000.0, rel=0.01)


def test_vfd_pali_thermopac_and_compressor_dprs_accuracy():
    """Real VFD DPR checks spanning B2 findings:
    1. Centrifugal pump with explicit post-VFD flow target (Pali Thermopac: 23 kW, 120 -> 96 m3/h = 80%,
       7,200 h/yr, Rs 4.6/kWh): affinity law matches the DPR's 80,812 kWh gross step, and net after 4% drive
       self-consumption (consumption_change: 165,600 -> 84,787 kWh) matches Rs 3.57 lakh within 0.1%.
    2. Positive-displacement refrigeration & screw compressors (Bhimavaram 60 HP: 37.1 -> 20.4 kW for
       700 h/yr at Rs 3.75/kWh -> Rs 44,000; Batala screw compressor: 7.5 kW x 1,250 unload h/yr over
       45,270 kWh total -> Rs 47,000) match measured before/after or evidenced fraction within 1%."""
    pali_gross = run(
        "pump_fan_affinity",
        {
            "motor_kw": 23.0,
            "current_flow_pct": 100.0,
            "required_flow_pct": 96.0 / 120.0 * 100.0,
            "operating_hours_per_year": 7200.0,
            "energy_rate_per_kwh": 4.6,
        },
    )
    assert pali_gross.outputs["annual_energy_savings_kwh"] == pytest.approx(80_812.0, rel=1e-4)

    pali_net = run(
        "consumption_change",
        {
            "s1_carrier": "electricity",
            "s1_unit": "kWh",
            "s1_annual_before": 165_600.0,
            "s1_annual_after": 84_787.0 + 3_232.0,
            "s1_price_per_unit": 4.6,
        },
    )
    assert pali_net.outputs["annual_cost_savings"] == pytest.approx(357_000.0, rel=0.01)

    bhimavaram_60hp = run(
        "consumption_change",
        {
            "s1_carrier": "electricity",
            "s1_unit": "kWh",
            "s1_annual_before": 37.1 * 700.0,
            "s1_annual_after": 20.4 * 700.0,
            "s1_price_per_unit": 3.75,
        },
    )
    assert bhimavaram_60hp.outputs["annual_cost_savings"] == pytest.approx(44_000.0, rel=0.01)

    batala_screw = run(
        "compressed_air_vfd",
        {
            "compressor_kw": 22.0,
            "operating_hours_per_year": 3600.0,
            "load_factor_pct": (22.0 * 1260.0 + 7.5 * 2340.0) / (22.0 * 3600.0) * 100.0,
            "energy_rate_per_kwh": 5.0,
            "vfd_savings_fraction": (7.5 * 1250.0) / 45_270.0,
            "savings_basis": "Batala DPR: 7.5 kW unload x 5 h/day x 250 days = 9,375 kWh/yr",
        },
    )
    assert batala_screw.outputs["annual_cost_savings"] == pytest.approx(47_000.0, rel=0.01)


def test_calculator_specs_document_applicability_and_guardrails():
    """Verify B3/B4 applicability descriptions remain present in exported CalcSpecs."""
    specs = {spec.name: spec for spec in list_specs()}

    pump_fan = specs["pump_fan_affinity"]
    assert "positive-displacement" in pump_fan.description.lower()
    assert "refrigeration compressor" in pump_fan.description.lower()
    req_flow = next(f for f in pump_fan.input_fields if f.name == "required_flow_pct")
    assert "never an existing baseline" in (req_flow.description or "").lower()

    pct = specs["percentage_saving"]
    assert "dissimilar equipment" in pct.description.lower()

    whr = specs["waste_heat_recovery"]
    assert "air_density_kg_per_m3" in whr.description
