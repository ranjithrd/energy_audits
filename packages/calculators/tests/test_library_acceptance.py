"""Public-interface acceptance checks across every registered calculator family.

All references here are synthetic; this suite is not a substitute for verified DPR examples.
"""

import json
from copy import deepcopy
from math import isfinite
from random import Random

import pytest
from calculators import list_specs, run
from contracts import AuditReport, CalcResult, Measure

SCENARIOS = [
    (
        "boiler_combustion",
        {
            "fuel_type": "furnace_oil",
            "annual_fuel_consumption": 10000,
            "fuel_cost_per_unit": 5,
            "baseline_efficiency_pct": 60,
            "target_efficiency_pct": 80,
        },
        {"annual_fuel_savings": 2500, "annual_cost_savings": 12500},
    ),
    (
        "efficient_motor",
        {
            "rated_kw": 40,
            "load_factor_pct": 50,
            "baseline_efficiency_pct": 80,
            "target_efficiency_pct": 100,
            "operating_hours_per_year": 2000,
            "energy_rate_per_kwh": 4,
        },
        {"annual_energy_savings_kwh": 10000, "annual_cost_savings": 40000},
    ),
    (
        "pump_fan_affinity",
        {
            "motor_kw": 16,
            "current_flow_pct": 100,
            "required_flow_pct": 50,
            "operating_hours_per_year": 2000,
            "energy_rate_per_kwh": 4,
        },
        {"annual_energy_savings_kwh": 28000, "annual_cost_savings": 112000},
    ),
    (
        "finance_metrics",
        {
            "investment": 1000,
            "annual_savings": 600,
            "project_life_years": 2,
            "discount_rate_pct": 0,
            "annual_debt_service": 300,
        },
        {"npv": 200, "payback_years": 5 / 3, "irr": 0.1306623862918075, "dscr": 2},
    ),
    (
        "co2_savings",
        {"energy_source": "grid_electricity", "annual_quantity_saved": 10000},
        {"co2_savings_tonnes_per_year": 7.1},
    ),
    (
        "compressed_air_vfd",
        {
            "compressor_kw": 50,
            "load_factor_pct": 80,
            "operating_hours_per_year": 2000,
            "energy_rate_per_kwh": 5,
            "vfd_savings_fraction": 0.25,
            "savings_basis": "Synthetic 40 to 30 kW",
        },
        {"annual_energy_savings_kwh": 20000, "annual_cost_savings": 100000},
    ),
    (
        "insulation_heat_loss",
        {
            "geometry": "plane",
            "surface_area_m2": 10,
            "surface_temp_c": 120,
            "ambient_temp_c": 20,
            "insulation_thickness_mm": 50,
            "operating_hours_per_year": 2000,
            "fuel_cost_per_unit_energy": 2,
            "insulation_conductivity_w_mk": 0.05,
            "surface_heat_transfer_coefficient_w_m2k": 10,
            "heat_supply_efficiency_pct": 80,
        },
        {"annual_heat_loss_savings": 200000 / 11, "annual_cost_savings": 500000 / 11},
    ),
    (
        "bill_based_checks",
        {
            "check_type": "power_factor",
            "billing_data": {
                "billing_basis": "Synthetic annual adjustment tariff",
                "annual_eligible_charge": 100000,
                "baseline_adjustment_pct": 5,
                "proposed_adjustment_pct": -2,
            },
        },
        {"annual_savings_or_penalty": 7000, "annual_baseline_cost": 105000, "annual_proposed_cost": 98000},
    ),
    (
        "bill_based_checks",
        {
            "check_type": "contract_demand",
            "billing_data": {
                "billing_basis": "Synthetic flat monthly contract charge",
                "current_contract_demand_kva": 400,
                "proposed_contract_demand_kva": 300,
                "minimum_required_demand_kva": 250,
                "demand_rate_per_kva_per_month": 200,
                "billing_months_per_year": 12,
            },
        },
        {"annual_savings_or_penalty": 240000, "annual_baseline_cost": 960000, "annual_proposed_cost": 720000},
    ),
    (
        "bill_based_checks",
        {
            "check_type": "time_of_day",
            "billing_data": {
                "billing_basis": "Synthetic annual load-shift schedule",
                "annual_shiftable_kwh": 10000,
                "source_rate_per_kwh": 10,
                "destination_rate_per_kwh": 6,
            },
        },
        {"annual_savings_or_penalty": 40000, "annual_baseline_cost": 100000, "annual_proposed_cost": 60000},
    ),
    (
        "bill_based_checks",
        {
            "check_type": "dg_vs_grid",
            "billing_data": {
                "billing_basis": "Synthetic matched delivered kWh",
                "annual_kwh_to_replace": 10000,
                "diesel_litres_per_kwh": 0.3,
                "diesel_price_per_litre": 100,
                "dg_variable_om_per_kwh": 2,
                "grid_rate_per_kwh": 8,
            },
        },
        {"annual_savings_or_penalty": 240000, "annual_baseline_cost": 320000, "annual_proposed_cost": 80000},
    ),
    # Families added from the DPR coverage table. Expected values are worked by hand.
    (
        "waste_heat_recovery",
        {
            "fuel_type": "coal",
            "fuel_calorific_value_kcal": 4000,
            "heater_efficiency_pct": 80,
            "fuel_cost_per_unit": 5,
            "mass_flow_kg_per_hr": 1000,
            "specific_heat_kcal_per_kg_c": 0.24,
            "temperature_gain_c": 100,
            "operating_hours_per_year": 5000,
        },
        {"annual_heat_kcal": 1.2e8, "annual_fuel_savings": 37500, "annual_cost_savings": 187500},
    ),
    (
        "solar_water_heating",
        {
            "fuel_type": "wood",
            "fuel_calorific_value_kcal": 3200,
            "heater_efficiency_pct": 60,
            "fuel_cost_per_unit": 4,
            "litres_per_day": 1000,
            "temperature_rise_c": 40,
            "days_per_year": 300,
            "solar_fraction_pct": 100,
        },
        {"annual_heat_kcal": 1.2e7, "annual_fuel_savings": 6250, "annual_cost_savings": 25000},
    ),
    (
        "fuel_switch",
        {
            "baseline_fuel_type": "furnace_oil",
            "annual_baseline_fuel": 10000,
            "baseline_calorific_value_kcal": 10000,
            "baseline_efficiency_pct": 50,
            "baseline_fuel_cost_per_unit": 40,
            "new_fuel_type": "producer_gas_wood",
            "new_calorific_value_kcal": 1250,
            "new_efficiency_pct": 80,
            "new_fuel_cost_per_unit": 2,
            "added_annual_cost": 50000,
        },
        {"annual_new_fuel": 50000, "annual_cost_savings": 250000},
    ),
    (
        "specific_energy_reduction",
        {
            "energy_unit": "kWh",
            "output_unit": "tonne",
            "baseline_energy_per_output": 500,
            "proposed_energy_per_output": 400,
            "annual_output": 1000,
            "energy_cost_per_unit": 7,
        },
        {"annual_energy_savings": 100000, "annual_cost_savings": 700000},
    ),
    (
        "refrigeration_efficiency",
        {
            "refrigeration_load_tr": 100,
            "baseline_kw_per_tr": 1.2,
            "proposed_kw_per_tr": 0.9,
            "operating_hours_per_year": 4000,
            "energy_rate_per_kwh": 6,
        },
        {"annual_energy_savings_kwh": 120000, "annual_cost_savings": 720000},
    ),
    (
        "captive_generation",
        {
            "average_output_kw": 500,
            "operating_hours_per_year": 6000,
            "grid_tariff_per_kwh": 9,
            "generation_cost_per_kwh": 5,
        },
        {"annual_generation_kwh": 3e6, "annual_cost_savings": 1.2e7},
    ),
    (
        "lighting_retrofit",
        {
            "lamp_count": 100,
            "baseline_watts_per_lamp": 40,
            "proposed_watts_per_lamp": 18,
            "operating_hours_per_year": 3000,
            "energy_rate_per_kwh": 8,
        },
        {"annual_energy_savings_kwh": 6600, "annual_cost_savings": 52800},
    ),
    (
        "percentage_saving",
        {
            "energy_unit": "kWh",
            "baseline_annual_consumption": 100000,
            "saving_pct": 5,
            "energy_cost_per_unit": 6,
            "saving_basis": "Synthetic 5% from a cited trial",
        },
        {"annual_energy_savings": 5000, "annual_cost_savings": 30000},
    ),
    (
        "consumption_change",
        {
            "s1_carrier": "coal",
            "s1_unit": "kg",
            "s1_annual_before": 10000,
            "s1_annual_after": 0,
            "s1_price_per_unit": 8,
            "s2_carrier": "electricity",
            "s2_unit": "kWh",
            "s2_annual_before": 0,
            "s2_annual_after": 1000,
            "s2_price_per_unit": 7,
        },
        {"annual_cost_savings": 73000, "annual_energy_savings_kwh": -1000},
    ),
    (
        "recovered_heat",
        {
            "heat_recovered_kcal_per_hr": 20000,
            "operating_hours_per_year": 5000,
            "fuel_type": "wood",
            "fuel_calorific_value_kcal": 2500,
            "heater_efficiency_pct": 50,
            "fuel_cost_per_unit": 4,
        },
        {"annual_heat_kcal": 1e8, "annual_fuel_savings": 80000, "annual_cost_savings": 320000},
    ),
    (
        "motor_input_power",
        {
            "measured_input_kw": 47,
            "baseline_efficiency_pct": 80,
            "target_efficiency_pct": 94,
            "operating_hours_per_year": 4000,
            "energy_rate_per_kwh": 5,
        },
        {"annual_energy_savings_kwh": 28000, "annual_cost_savings": 140000},
    ),
]
IDS = [
    name + ("-" + inputs["check_type"] if name == "bill_based_checks" else "")
    for name, inputs, _ in SCENARIOS
]


@pytest.fixture(params=SCENARIOS, ids=IDS)
def scenario(request):
    return deepcopy(request.param)


def test_every_registered_family_has_acceptance_scenario():
    assert {name for name, _, _ in SCENARIOS} == {spec.name for spec in list_specs()}
    assert len(IDS) == len(set(IDS))


def test_public_call_matches_independent_reference(scenario):
    name, inputs, expected = scenario
    result = run(name, inputs)
    assert result.calculator_name == name
    assert result.outputs == pytest.approx(expected, rel=1e-12, abs=1e-10)
    spec = next(spec for spec in list_specs() if spec.name == name)
    assert set(result.outputs) == set(spec.output_fields)
    assert all(isfinite(value) and not isinstance(value, bool) for value in result.outputs.values())
    assert len(result.trace) >= 3 and all(isinstance(line, str) and line.strip() for line in result.trace)


def test_calls_are_repeatable_and_do_not_mutate_inputs(scenario):
    name, inputs, _ = scenario
    original = deepcopy(inputs)
    first = run(name, inputs)
    assert inputs == original
    assert first == run(name, inputs)
    first.outputs.clear()
    assert run(name, inputs).outputs


def test_normalized_inputs_can_be_replayed(scenario):
    name, inputs, _ = scenario
    result = run(name, inputs)
    replay = run(name, json.loads(json.dumps(result.inputs, allow_nan=False)))
    assert replay.outputs == result.outputs
    assert CalcResult.model_validate_json(result.model_dump_json()) == result


def test_result_fits_existing_audit_report_contract(scenario):
    name, inputs, _ = scenario
    result = run(name, inputs)
    report = AuditReport(
        unit_name="Synthetic acceptance facility",
        measures=[
            Measure(
                title=name,
                technology=name,
                description="Calculator-side serialization check",
                calculation=result,
            )
        ],
    )
    text = json.dumps(report.model_dump(), allow_nan=False)
    restored = AuditReport.model_validate_json(text)
    assert restored.measures[0].calculation == result


def test_public_required_fields_and_unknown_fields(scenario):
    name, inputs, _ = scenario
    spec = next(spec for spec in list_specs() if spec.name == name)
    for field in spec.input_fields:
        if field.required:
            with pytest.raises(ValueError, match="missing required inputs"):
                run(name, {key: value for key, value in inputs.items() if key != field.name})
    with pytest.raises(ValueError):
        run(name, {**inputs, "unexpected_input": 1})


@pytest.mark.parametrize("scenario_index", [1, 2, 5])
def test_electrical_savings_to_co2_and_finance(scenario_index):
    name, inputs, expected = deepcopy(SCENARIOS[scenario_index])
    equipment = run(name, inputs)
    co2 = run(
        "co2_savings",
        {
            "energy_source": "grid_electricity",
            "annual_quantity_saved": equipment.outputs["annual_energy_savings_kwh"],
        },
    )
    finance = run(
        "finance_metrics",
        {
            "investment": 2 * equipment.outputs["annual_cost_savings"],
            "annual_savings": equipment.outputs["annual_cost_savings"],
            "project_life_years": 5,
            "discount_rate_pct": 0,
        },
    )
    assert co2.outputs["co2_savings_tonnes_per_year"] == pytest.approx(
        expected["annual_energy_savings_kwh"] * 0.000710,
    )
    assert finance.outputs["payback_years"] == pytest.approx(2)
    assert finance.outputs["npv"] == pytest.approx(3 * expected["annual_cost_savings"])


def test_boiler_fuel_savings_to_explicit_mass_factor():
    name, inputs, _ = deepcopy(SCENARIOS[0])
    boiler = run(name, inputs)
    co2 = run(
        "co2_savings",
        {
            "energy_source": "furnace_oil",
            "annual_quantity_saved": boiler.outputs["annual_fuel_savings"],
            "quantity_unit": "kg",
            "emission_factor_kg_co2_per_unit": 3,
            "factor_source": "Synthetic acceptance factor, kg CO2/kg of the same fuel",
        },
    )
    assert co2.outputs["co2_savings_tonnes_per_year"] == 7.5


def test_two_hundred_fifty_composed_motor_workflows():
    rng = Random(75)
    for _ in range(250):
        rated = rng.randint(1, 1000)
        hours = rng.randint(1, 8784)
        tariff = rng.randint(1, 20)
        equipment = run(
            "efficient_motor",
            {
                "rated_kw": rated,
                "load_factor_pct": 50,
                "baseline_efficiency_pct": 80,
                "target_efficiency_pct": 100,
                "operating_hours_per_year": hours,
                "energy_rate_per_kwh": tariff,
            },
        )
        # 50% shaft loading needs 62.5% of rated electrical kW before and 50% after.
        expected_kwh = rated * hours / 8
        assert equipment.outputs["annual_energy_savings_kwh"] == pytest.approx(expected_kwh)
        co2 = run(
            "co2_savings",
            {
                "energy_source": "grid_electricity",
                "annual_quantity_saved": equipment.outputs["annual_energy_savings_kwh"],
            },
        )
        cost = equipment.outputs["annual_cost_savings"]
        finance = run(
            "finance_metrics",
            {
                "investment": 2 * cost,
                "annual_savings": cost,
                "project_life_years": 5,
                "discount_rate_pct": 0,
            },
        )
        assert co2.outputs["co2_savings_tonnes_per_year"] == pytest.approx(expected_kwh * 0.000710)
        assert finance.outputs["npv"] == pytest.approx(3 * expected_kwh * tariff)
