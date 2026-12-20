from contracts import AuditReport, CalcResult, CaseChunk, DPRRecord, Measure, UnitBaseline


def test_unit_baseline_round_trip():
    unit = UnitBaseline(unit_name="Oil Mill Co", sector="food_processing", cluster="pali")
    assert UnitBaseline.model_validate_json(unit.model_dump_json()) == unit


def test_audit_report_nests_calc_result_and_case_chunk():
    chunk = CaseChunk(
        chunk_id="c1",
        text="Replacing the boiler burner saved 12% fuel.",
        source_id="dpr-001",
        source_type="dpr",
        cluster="pali",
        technology="boiler",
    )
    calc = CalcResult(
        calculator_name="boiler_combustion",
        inputs={"fuel_type": "furnace_oil"},
        outputs={"annual_savings": 150000.0},
        trace=["computed flue gas loss", "applied efficiency gain"],
    )
    measure = Measure(
        title="Upgrade boiler burner",
        technology="boiler",
        description="Install a modern burner with O2 trim control.",
        cited_cases=[chunk],
        calculation=calc,
    )
    report = AuditReport(unit_name="Oil Mill Co", measures=[measure])
    assert report.measures[0].cited_cases[0].source_id == "dpr-001"


def test_dpr_record_requires_core_fields():
    record = DPRRecord(
        dpr_id="dpr-001",
        cluster="pali",
        technology="boiler",
        calculator_name="boiler_combustion",
        formula="savings = fuel_baseline * efficiency_gain",
        source_document="BEE_DPR_Pali_2019.pdf",
    )
    assert record.payback_years is None


def test_dpr_record_keeps_cited_inputs_and_flags():
    from contracts import CitedValue

    record = DPRRecord(
        dpr_id="dpr-alwar-translucent",
        cluster="alwar",
        technology="translucent_sheet",
        calculator_name="lighting",
        formula="",
        source_document="alwar.pdf",
        inputs=[CitedValue(name="lamp_w", value=40, unit="W", page=12)],
        flags=["report: NPV recomputes to 8621"],
    )
    assert DPRRecord.model_validate_json(record.model_dump_json()) == record


def test_manual_measure_round_trips():
    from contracts import ManualMeasure

    measure = ManualMeasure(
        measure_id="manual-alwar-apfc",
        cluster="alwar",
        title="Installation of APFC",
        technology="apfc",
        calculator_name="power_factor",
        scope="cluster",
        annual_savings_inr=1_020_000,
        source_document="Alwar_Oil Mill.pdf",
        source_pages=[70, 100],
    )
    assert ManualMeasure.model_validate_json(measure.model_dump_json()) == measure
