"""Worked examples from DPRs whose saving is stated from measured or quoted consumption."""

import pytest
from calculators import run


def test_vfd_measured_power_before_and_after():
    # Bhimavaram 150 HP compressor VFD: 103.7 kW without, 57 kW with, 2 h/day x 350 days, Rs 7/kWh (example).
    hours = 2 * 350
    result = run(
        "consumption_change",
        {
            "s1_carrier": "electricity",
            "s1_unit": "kWh",
            "s1_annual_before": 103.7 * hours,
            "s1_annual_after": 57.0 * hours,
            "s1_price_per_unit": 7.0,
        },
    )
    assert result.outputs["annual_energy_savings_kwh"] == pytest.approx(46.7 * hours)
    assert result.outputs["annual_cost_savings"] == pytest.approx(46.7 * hours * 7.0)


def test_fuel_switch_with_added_electricity_nets_the_new_cost():
    result = run(
        "consumption_change",
        {
            "s1_carrier": "coal",
            "s1_unit": "kg",
            "s1_annual_before": 45000.0,
            "s1_annual_after": 0.0,
            "s1_price_per_unit": 4.5,
            "s2_carrier": "wood",
            "s2_unit": "kg",
            "s2_annual_before": 0.0,
            "s2_annual_after": 60000.0,
            "s2_price_per_unit": 2.5,
            "s3_carrier": "electricity",
            "s3_unit": "kWh",
            "s3_annual_before": 0.0,
            "s3_annual_after": 2000.0,
            "s3_price_per_unit": 6.0,
        },
    )
    assert result.outputs["annual_cost_savings"] == pytest.approx(202500 - 150000 - 12000)
    assert result.outputs["annual_energy_savings_kwh"] == pytest.approx(-2000)


def test_a_stream_must_be_complete():
    with pytest.raises(ValueError, match="s2"):
        run(
            "consumption_change",
            {
                "s1_carrier": "electricity",
                "s1_unit": "kWh",
                "s1_annual_before": 10.0,
                "s1_annual_after": 5.0,
                "s1_price_per_unit": 6.0,
                "s2_carrier": "wood",
            },
        )


def test_recovered_heat_to_fuel():
    # 46,690 kcal/hr avoided for 6000 h, furnace oil at 10,000 kcal/kg and 80% efficiency, Rs 40/kg.
    result = run(
        "recovered_heat",
        {
            "heat_recovered_kcal_per_hr": 46690.0,
            "operating_hours_per_year": 6000.0,
            "fuel_type": "furnace oil",
            "fuel_calorific_value_kcal": 10000.0,
            "heater_efficiency_pct": 80.0,
            "fuel_cost_per_unit": 40.0,
        },
    )
    fuel = 46690 * 6000 / (10000 * 0.8)
    assert result.outputs["annual_fuel_savings"] == pytest.approx(fuel)
    assert result.outputs["annual_cost_savings"] == pytest.approx(fuel * 40)


def test_motor_from_measured_input_power():
    result = run(
        "motor_input_power",
        {
            "measured_input_kw": 30.0,
            "baseline_efficiency_pct": 85.0,
            "target_efficiency_pct": 94.0,
            "operating_hours_per_year": 4800.0,
            "energy_rate_per_kwh": 6.0,
        },
    )
    saved_kw = 30.0 - 30.0 * 85 / 94
    assert result.outputs["annual_energy_savings_kwh"] == pytest.approx(saved_kw * 4800)
