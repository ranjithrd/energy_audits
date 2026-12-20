"""Validate exported Draft 2020-12 schemas independently of Pydantic runtime calls."""

import json
from copy import deepcopy
from itertools import product

import pytest
from calculators import get_input_schema, list_specs, run
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError as SchemaValidationError
from test_library_acceptance import IDS, SCENARIOS


@pytest.mark.parametrize("name", [spec.name for spec in list_specs()])
def test_schema_is_valid_serializable_and_fresh(name):
    schema = get_input_schema(name)
    Draft202012Validator.check_schema(schema)
    assert json.loads(json.dumps(schema, allow_nan=False)) == schema
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    original = deepcopy(schema)
    schema.clear()
    assert get_input_schema(name) == original


def test_nested_schema_changes_cannot_mutate_future_results():
    original = get_input_schema("co2_savings")
    altered = get_input_schema("co2_savings")
    altered["allOf"][0]["then"]["properties"]["quantity_unit"]["enum"].append("invalid")
    assert get_input_schema("co2_savings") == original


@pytest.mark.parametrize("name,inputs,expected", SCENARIOS, ids=IDS)
def test_examples_and_resolved_inputs_validate(name, inputs, expected):
    validator = Draft202012Validator(get_input_schema(name))
    validator.validate(inputs)
    result = run(name, deepcopy(inputs))
    validator.validate(result.inputs)
    assert result.outputs == pytest.approx(expected)


@pytest.mark.parametrize("name,inputs,expected", SCENARIOS, ids=IDS)
def test_missing_required_and_extra_fields_match_runtime(name, inputs, expected):
    validator = Draft202012Validator(get_input_schema(name))
    spec = next(spec for spec in list_specs() if spec.name == name)
    for field in spec.input_fields:
        if field.required:
            changed = {key: value for key, value in inputs.items() if key != field.name}
            with pytest.raises(SchemaValidationError):
                validator.validate(changed)
            with pytest.raises(ValueError):
                run(name, changed)
    with pytest.raises(SchemaValidationError):
        validator.validate({**inputs, "unexpected": 1})


@pytest.mark.parametrize("name,inputs,expected", SCENARIOS, ids=IDS)
def test_numeric_types_and_nonblank_strings(name, inputs, expected):
    schema = get_input_schema(name)
    validator = Draft202012Validator(schema)
    optional = {
        field
        for field, prop in schema.get("properties", {}).items()
        if {"type": "null"} in prop.get("anyOf", [])
    }
    for field, value in inputs.items():
        if isinstance(value, (int, float)):
            for invalid in [True, "123", None]:
                # A nullable input may be left out as null (finance's debt service, a second fuel stream).
                if field in optional and invalid is None:
                    validator.validate({**inputs, field: None})
                    continue
                with pytest.raises(SchemaValidationError):
                    validator.validate({**inputs, field: invalid})
    if name == "bill_based_checks":
        with pytest.raises(SchemaValidationError):
            validator.validate({**inputs, "billing_data": {**inputs["billing_data"], "billing_basis": " "}})
    elif name in {"boiler_combustion", "compressed_air_vfd"}:
        field = "fuel_type" if name == "boiler_combustion" else "savings_basis"
        with pytest.raises(SchemaValidationError):
            validator.validate({**inputs, field: " "})


@pytest.mark.parametrize("check_type", ["power_factor", "contract_demand", "time_of_day", "dg_vs_grid"])
def test_bill_discriminator_has_correct_nested_fields(check_type):
    schema = get_input_schema("bill_based_checks")
    assert schema["discriminator"]["propertyName"] == "check_type"
    assert set(schema["discriminator"]["mapping"]) == {
        "power_factor",
        "contract_demand",
        "time_of_day",
        "dg_vs_grid",
    }
    validator = Draft202012Validator(schema)
    inputs = deepcopy(
        next(
            inputs
            for name, inputs, _ in SCENARIOS
            if name == "bill_based_checks" and inputs["check_type"] == check_type
        )
    )
    for field in inputs["billing_data"]:
        broken = deepcopy(inputs)
        del broken["billing_data"][field]
        with pytest.raises(SchemaValidationError):
            validator.validate(broken)
    wrong_type = {**inputs, "check_type": "unknown"}
    with pytest.raises(SchemaValidationError):
        validator.validate(wrong_type)


@pytest.mark.parametrize(
    "source", ["grid_electricity", "furnace_oil", "coal", "diesel", "biomass", "hard_coke", "natural_gas"]
)
def test_co2_conditional_matrix(source):
    validator = Draft202012Validator(get_input_schema("co2_savings"))
    for has_unit, has_factor, has_source in product([False, True], repeat=3):
        inputs = {"energy_source": source, "annual_quantity_saved": 1000}
        if has_unit:
            inputs["quantity_unit"] = (
                "kWh" if source == "grid_electricity" else ("SCM" if source == "natural_gas" else "kg")
            )
        if has_factor:
            inputs["emission_factor_kg_co2_per_unit"] = 2.5
        if has_source:
            inputs["factor_source"] = "Synthetic schema test factor"
        runtime_valid = True
        try:
            run("co2_savings", inputs)
        except ValueError:
            runtime_valid = False
        assert validator.is_valid(inputs) == runtime_valid


@pytest.mark.parametrize(
    "source,unit",
    [
        ("grid_electricity", "kg"),
        ("coal", "litre"),
        ("biomass", "kWh"),
        ("diesel", "kWh"),
        ("natural_gas", "litre"),
        ("natural_gas", "kWh"),
    ],
)
def test_co2_incompatible_units(source, unit):
    validator = Draft202012Validator(get_input_schema("co2_savings"))
    inputs = {
        "energy_source": source,
        "annual_quantity_saved": 1000,
        "quantity_unit": unit,
        "emission_factor_kg_co2_per_unit": 2.5,
        "factor_source": "Synthetic unit test factor",
    }
    assert not validator.is_valid(inputs)


def test_co2_default_nulls_and_custom_provenance():
    validator = Draft202012Validator(get_input_schema("co2_savings"))
    default = {
        "energy_source": "grid_electricity",
        "annual_quantity_saved": 1000,
        "quantity_unit": None,
        "emission_factor_kg_co2_per_unit": None,
        "factor_source": None,
    }
    validator.validate(default)
    run("co2_savings", default)
    for factor in [None, 1]:
        assert not validator.is_valid(
            {
                **default,
                "emission_factor_kg_co2_per_unit": factor,
                "factor_source": " ",
            }
        )


def test_insulation_geometry_rules():
    inputs = deepcopy(next(inputs for name, inputs, _ in SCENARIOS if name == "insulation_heat_loss"))
    validator = Draft202012Validator(get_input_schema("insulation_heat_loss"))
    validator.validate(inputs)
    assert not validator.is_valid({**inputs, "pipe_outer_diameter_m": 0.1})
    validator.validate({**inputs, "pipe_outer_diameter_m": None})
    assert not validator.is_valid({**inputs, "geometry": "cylinder"})
    assert not validator.is_valid({**inputs, "geometry": "cylinder", "pipe_outer_diameter_m": None})
    validator.validate({**inputs, "geometry": "cylinder", "pipe_outer_diameter_m": 0.1})


def test_runtime_still_checks_cross_value_rules():
    inputs = deepcopy(next(inputs for name, inputs, _ in SCENARIOS if name == "insulation_heat_loss"))
    inputs["surface_temp_c"] = 10
    Draft202012Validator(get_input_schema("insulation_heat_loss")).validate(inputs)
    with pytest.raises(ValueError, match="cooling"):
        run("insulation_heat_loss", inputs)


def test_unknown_schema_name_has_clear_error():
    with pytest.raises(KeyError, match="unknown calculator"):
        get_input_schema("not_a_calculator")
