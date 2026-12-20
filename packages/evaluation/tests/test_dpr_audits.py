from contracts import AuditReport, CalcResult, CitedValue, DPRRecord, Measure
from data_pipeline.units import build_dpr_unit
from evaluation.dpr_audits import run, score, summary


def _record() -> DPRRecord:
    values = [
        ("wood_consumption_kg_hr", 144.0, "kg/hr", "baseline"),
        ("existing_efficiency_pct", 32.0, "%", "baseline"),
        ("wood_cost_rs_per_kg", 3.0, "Rs/kg", "price"),
        ("lng_cost_rs_per_nm3", 19.0, "Rs/Nm3", "price"),
        ("proposed_efficiency_pct", 80.0, "%", "proposed"),
        ("annual_fuel_saving", 9.0, "lakh", "baseline"),
    ]
    return DPRRecord(
        dpr_id="dpr-test",
        cluster="ahmedabad-chemical-cluster",
        technology="fuel_switch_gasifier",
        calculator_name="fuel_switch",
        formula="",
        source_document="t.pdf",
        annual_savings_value=100_000.0,
        inputs=[CitedValue(name=n, value=v, unit=u, role=r, page=1) for n, v, u, r in values],
    )


def test_dpr_unit_keeps_baseline_facts_and_hides_the_proposal():
    params = {r.parameter for r in build_dpr_unit(_record()).spot_readings}
    assert {"wood_consumption_kg_hr", "existing_efficiency_pct", "wood_cost_rs_per_kg"} <= params
    # The proposed fuel's price, the proposed efficiency and the stated saving would give the answer away.
    assert not params & {"lng_cost_rs_per_nm3", "proposed_efficiency_pct", "annual_fuel_saving"}


def _measure(family: str, savings: float, calculated: bool = True) -> Measure:
    calc = CalcResult(calculator_name="x", inputs={}, outputs={}, trace=[]) if calculated else None
    return Measure(
        title="m", technology=family, description="", annual_savings_value=savings, calculation=calc
    )


def test_score_compares_the_agents_figure_for_the_dprs_family():
    report = AuditReport(
        unit_name="u",
        measures=[_measure("fuel_switch_gasifier", 110_000.0), _measure("insulation", 5.0, False)],
    )
    result = score(_record(), report, 60.0)
    assert result.found and abs(result.relative_error - 0.10) < 1e-9
    assert result.unsupported == 1


def test_run_audits_the_dpr_unit_with_its_cluster_held_out():
    seen = []

    def auditor(unit, exclude, answerer):
        seen.append((unit.unit_name, exclude))
        return AuditReport(unit_name=unit.unit_name, measures=[]), None

    results = run([_record()], auditor)
    assert seen == [("Unit from dpr-test", "ahmedabad-chemical-cluster")]
    assert not results[0].found and "not proposed" in summary(results)


def test_ask_mode_starts_thin_and_answers_only_from_held_back_facts():
    from contracts import SpotReading
    from evaluation.simulated_auditor import SimulatedAuditor, split_facts
    from shared import ScriptedLLMClient

    readings = [
        SpotReading(parameter="rated_kw", value=11.0, unit="kW"),
        SpotReading(parameter="running_hours_per_day", value=16.0, unit="h"),
        SpotReading(parameter="measured_kw", value=8.0, unit="kW"),
    ]
    given, hidden = split_facts(readings)
    assert [r.parameter for r in given] == ["rated_kw"]
    # The model picks fact 1 and an index that does not exist; only the real fact is handed over.
    auditor = SimulatedAuditor(hidden, ScriptedLLMClient([], completions=['{"facts": [1, 7]}']))
    answers = auditor(["What is the measured load?"])
    assert [a.parameter for a in answers] == ["measured_kw"]
    assert [r.parameter for r in auditor.hidden] == ["running_hours_per_day"]


def test_screen_removes_only_named_facts_the_dpr_has(tmp_path, monkeypatch):
    from evaluation import unit_screen
    from shared import ScriptedLLMClient

    monkeypatch.setattr(unit_screen, "CACHE", tmp_path)
    llm = ScriptedLLMClient([], completions=['{"proposal_facts": ["wood_consumption_kg_hr", "made_up"]}'])
    names = unit_screen.screened_out(_record(), llm)
    assert names == {"wood_consumption_kg_hr"}
    # Cached: a second call needs no model.
    assert unit_screen.screened_out(_record(), None) == names
    params = {r.parameter for r in build_dpr_unit(_record(), names).spot_readings}
    assert "wood_consumption_kg_hr" not in params and "existing_efficiency_pct" in params


def test_raw_files_rescore_to_the_same_results(tmp_path):
    from evaluation.dpr_audits import rescore

    report = AuditReport(unit_name="u", measures=[_measure("fuel_switch_gasifier", 120_000.0)])
    original = run([_record()], lambda unit, exclude, answerer: (report, 0.03), out=tmp_path)
    assert rescore(tmp_path)[0].relative_error == original[0].relative_error == 0.2


def test_failed_audits_are_recorded_and_a_rerun_resumes(tmp_path):
    calls = []

    def flaky(unit, exclude, answerer):
        calls.append(unit.unit_name)
        if len(calls) == 1:
            raise RuntimeError("402 out of credit")
        return AuditReport(unit_name=unit.unit_name, measures=[]), 0.02

    assert run([_record()], flaky, out=tmp_path) == []
    assert (tmp_path / "error-full-dpr-test.txt").read_text().startswith("RuntimeError")
    assert len(run([_record()], flaky, out=tmp_path)) == 1
    # Done audits are not paid for again.
    assert run([_record()], flaky, out=tmp_path) == [] and len(calls) == 2


def test_a_dpr_the_calculator_reproduces_exactly_is_eligible():
    from evaluation.dpr_audits import reproducible

    record = _record().model_copy(
        update={
            "mapped_calculator": "lighting_retrofit",
            "annual_savings_value": 1000.0 * 2000 / 1000 * 5,
            "calculator_inputs": {
                "lamp_count": 100.0,
                "baseline_watts_per_lamp": 30.0,
                "proposed_watts_per_lamp": 20.0,
                "operating_hours_per_year": 2000.0,
                "energy_rate_per_kwh": 5.0,
            },
        }
    )
    assert reproducible(record)


def test_price_shift_raises_only_prices():
    from evaluation.dpr_audits import PRICE_SHIFT, _unit_for

    unit, _ = _unit_for(_record(), "price_shift", None)
    readings = {r.parameter: r.value for r in unit.spot_readings}
    assert readings["wood_cost_rs_per_kg"] == 3.0 * PRICE_SHIFT
    assert readings["wood_consumption_kg_hr"] == 144.0


def test_summary_adds_a_table_of_only_the_self_consistent_dprs():
    report = AuditReport(unit_name="u", measures=[_measure("fuel_switch_gasifier", 110_000.0)])
    flag = "report: payback stated 1.50y, investment/savings gives 2.10y"
    flagged = _record().model_copy(update={"dpr_id": "dpr-flagged", "flags": [flag]})
    clean, inconsistent = score(_record(), report, 60.0), score(flagged, report, 60.0)
    assert clean.consistent and not inconsistent.consistent
    text = summary([clean, inconsistent])
    head, _, consistent_table = text.partition("Self-consistent DPRs only")
    assert "| full | 2 | 2 | 2 |" in head
    assert "| full | 1 | 1 | 1 |" in consistent_table.split("| mode | DPR |")[0]
    assert "Self-consistent" not in summary([inconsistent])


def test_rescore_with_out_writes_summary_with_the_memorisation_ratio(tmp_path, monkeypatch):
    import sys

    from evaluation import dpr_audits

    run_dir = tmp_path / "run"
    for mode, savings in (("spec", 100_000.0), ("price_shift", 120_000.0)):
        report = AuditReport(unit_name="u", measures=[_measure("fuel_switch_gasifier", savings)])
        auditor = lambda unit, exclude, answerer, r=report: (r, None)  # noqa: E731
        dpr_audits.run([_record()], auditor, out=run_dir, mode=mode)
    out = tmp_path / "rescored"
    argv = ["dpr_audits", "--dprs", "unused.jsonl", "--rescore", str(run_dir), "--out", str(out)]
    monkeypatch.setattr(sys, "argv", argv)
    dpr_audits.main()
    text = (out / "summary.md").read_text()
    assert "median 1.20 (n=1)" in text
    assert len((out / "results.jsonl").read_text().splitlines()) == 2


def test_memorisation_ratio_pairs_price_shift_with_spec_for_the_same_dpr():
    from evaluation.dpr_audits import memorisation_ratio

    report = AuditReport(unit_name="u", measures=[_measure("fuel_switch_gasifier", 100_000.0)])
    shifted = AuditReport(unit_name="u", measures=[_measure("fuel_switch_gasifier", 130_000.0)])
    other = _record().model_copy(update={"dpr_id": "dpr-other"})
    results = [
        score(_record(), report, 1, "spec"),
        score(_record(), shifted, 1, "price_shift"),
        score(other, shifted, 1, "price_shift"),  # no spec run for this DPR: not paired
    ]
    assert memorisation_ratio(results) == (1.3, 1)
    assert memorisation_ratio(results[:1]) is None


def test_score_counts_only_numbers_the_agent_typed_unchecked():
    calc = CalcResult(
        calculator_name="x", inputs={"a": 1.0, "b": 80.0, "c": 0.0, "fuel": "wood"}, outputs={}, trace=[]
    )
    measure = _measure("fuel_switch_gasifier", 110_000.0).model_copy(
        update={
            "calculation": calc,
            "input_sources": {
                "a": "unit:spot_readings[0].value",
                "b": "stated:typical",
                "c": "stated:none in the baseline",
                "fuel": "stated:the fuel burned",  # a label, which constant: already allowed
            },
        }
    )
    result = score(_record(), AuditReport(unit_name="u", measures=[measure]), 1.0)
    assert result.typed_inputs == 2 and result.unsupported == 0
