from contracts import CitedValue, DPRRecord
from data_pipeline.extraction.calc_inputs import CalcMapping, resolve


def _record() -> DPRRecord:
    values = [
        ("rated_power", 11.0, "kW"),
        ("old_efficiency", 0.8, "ratio"),
        ("new_efficiency", 92.2, "%"),
        ("running_hours_per_day", 17.0, "hrs/day"),
        ("operating_days", 300.0, "days/yr"),
        ("tariff", 4.8, "Rs/kWh"),
        ("power_saving", 1.4, "kW"),
    ]
    return DPRRecord(
        dpr_id="dpr-test",
        cluster="alwar-oil-mills-cluster",
        technology="efficient_motor",
        calculator_name="efficient_motor",
        formula="",
        source_document="test.pdf",
        inputs=[CitedValue(name=n, value=v, unit=u, page=1) for n, v, u in values],
    )


MAPPING = {
    "rated_kw": "rated_power",
    "load_factor_pct": "100",
    "baseline_efficiency_pct": "old_efficiency * 100",
    "target_efficiency_pct": "new_efficiency",
    "operating_hours_per_year": "running_hours_per_day * operating_days",
    "energy_rate_per_kwh": "tariff",
}


def test_formulas_are_evaluated_by_code():
    _, inputs, note = resolve(_record(), CalcMapping(fits=True, inputs=MAPPING))
    assert note is None
    assert inputs["baseline_efficiency_pct"] == 80.0
    assert inputs["operating_hours_per_year"] == 5100.0


def test_the_dprs_own_result_cannot_be_an_input():
    mapping = MAPPING | {"rated_kw": "power_saving / 0.746 * 0.746"}
    _, inputs, note = resolve(_record(), CalcMapping(fits=True, inputs=mapping))
    assert inputs == {} and "result" in note


def test_numbers_other_than_conversions_are_rejected():
    _, inputs, note = resolve(_record(), CalcMapping(fits=True, inputs=MAPPING | {"load_factor_pct": "75"}))
    assert inputs == {} and "not unit conversions" in note


def test_unknown_names_are_rejected():
    _, inputs, note = resolve(_record(), CalcMapping(fits=True, inputs=MAPPING | {"rated_kw": "motor_kw"}))
    assert inputs == {} and "not a DPR input" in note


def test_a_dpr_that_does_not_fit_says_why():
    _, inputs, note = resolve(_record(), CalcMapping(fits=False, reason="eco-ventilator, not a motor"))
    assert inputs == {} and "eco-ventilator" in note


def test_a_better_matching_calculator_can_be_chosen():
    mapping = CalcMapping(
        fits=True,
        calculator="lighting_retrofit",
        inputs={
            "lamp_count": "operating_days",
            "baseline_watts_per_lamp": "rated_power * 1000",
            "proposed_watts_per_lamp": "new_efficiency",
            "operating_hours_per_year": "running_hours_per_day * operating_days",
            "energy_rate_per_kwh": "tariff",
        },
    )
    calculator, inputs, note = resolve(_record(), mapping)
    assert calculator == "lighting_retrofit" and note is None and inputs["baseline_watts_per_lamp"] == 11000.0


def test_attach_records_why_nothing_fits(tmp_path, monkeypatch):
    from data_pipeline.extraction import calc_inputs

    monkeypatch.setattr(calc_inputs, "cache_dir", lambda root: tmp_path)
    record = _record()
    (tmp_path / f"{record.dpr_id}.json").write_text(
        CalcMapping(fits=False, exclusion="out_of_scope", reason="production cost").model_dump_json()
    )
    calc_inputs.attach([record], tmp_path)
    assert record.calculator_status == "out_of_scope" and "production cost" in record.calculator_inputs_note
