from data_pipeline.extraction.checks import (
    check_agreement,
    check_evidence,
    check_financials,
    check_headline,
    check_steps,
    irr,
    npv,
    relocate_citations,
    safe_eval,
)
from data_pipeline.extraction.extract import parse_record
from data_pipeline.extraction.pdf_text import render_for_llm
from data_pipeline.extraction.schema import (
    CalcStep,
    Conflict,
    ConflictValue,
    Evidence,
    ExtractedDPR,
    FinancialAssumptions,
    Parameter,
    YearRow,
)

PAGE = "Annual saving = 6 kW x Rs 4.8/kWh x 4775 hrs x 0.4 = Rs 0.55 Lakh  Investment = Rs 1.2 Lakhs"
# Figures printed in the Alwar translucent sheet DPR.
TRANSLUCENT_FLOWS = [-16254, 9119.50, 6353.06, 6212.36, 6070.76, 5972.62]


def _ev(value, unit, quote="Rs 1.2 Lakhs"):
    return Evidence(value=value, unit=unit, quote=quote, page=1)


def _param(name, value, unit):
    return Parameter(name=name, value=value, unit=unit, quote=str(value), page=1)


def _alwar(**overrides):
    fields = dict(
        measure_title="VFD",
        technology="compressed_air",
        investment=_ev(1.2, "lakh"),
        annual_savings=_ev(0.55, "lakh", "Rs 0.55 Lakh"),
        payback_years=_ev(2.1, "years", "2.1"),
    )
    return ExtractedDPR(**(fields | overrides))


def _translucent(**overrides):
    fields = dict(
        investment=_ev(16254, "rs"),
        annual_savings=_ev(9700, "rs"),
        payback_years=_ev(20, "months"),
        npv=_ev(8621, "rs"),
        irr_pct=_ev(33.5, "%"),
        assumptions=FinancialAssumptions(discount_rate_pct=_ev(10, "%")),
        yearly=[
            YearRow(year=i, net_cash_inflow=flow) for i, flow in enumerate(TRANSLUCENT_FLOWS[1:], start=1)
        ],
    )
    return _alwar(**(fields | overrides))


def test_real_alwar_figures_pass_headline_checks():
    assert check_headline(_alwar()) == []


def test_lakh_slip_is_caught_by_payback():
    flags = check_headline(_alwar(investment=_ev(1.2, "rs")))
    assert any("payback" in f for f in flags)


def test_value_not_on_cited_page_is_flagged():
    record = _alwar(investment=_ev(9.9, "lakh"))
    assert any("not on page" in f for f in check_evidence(record, [PAGE]))


def test_reformatted_quote_passes_when_value_is_on_page():
    record = _alwar(investment=_ev(1.2, "lakh", "Investment: 1.2"))
    assert not any("investment" in f for f in check_evidence(record, [PAGE]))


def test_wrong_page_is_flagged_even_when_value_exists_elsewhere():
    record = _alwar(parameters=[_param("kw", 6, "kW")])
    flags = check_evidence(record, ["none", "none", "none", PAGE])
    assert any("parameter:kw" in f and "found elsewhere" in f for f in flags)


def test_conflict_values_must_be_on_their_cited_page():
    conflict = Conflict(field="x", values=[ConflictValue(value=9.9, unit="rs", page=1, quote="9.9")])
    assert any("conflict x" in f for f in check_evidence(_alwar(conflicts=[conflict]), [PAGE]))


def test_report_number_wrapped_in_object_is_unwrapped():
    assert _alwar(report_number={"value": "ALW/COM/VFD/13"}).report_number == "ALW/COM/VFD/13"


def test_models_compare_after_unit_conversion():
    assert check_agreement(_alwar(), _alwar(investment=_ev(120000, "rs"))) == []
    assert check_agreement(_alwar(), _alwar(investment=_ev(2.0, "lakh")))


def test_safe_eval_rejects_code():
    assert safe_eval("2 ** 3 + x", {"x": 1}) == 9
    try:
        safe_eval("__import__('os')", {})
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def test_rs_dot_prefix_is_read_as_one_number():
    record = _alwar(investment=_ev(4.8, "rs", "Rs.4.8"), annual_savings=None, payback_years=None)
    assert check_evidence(record, ["Tariff Rs.4.8/kWh"]) == []


def test_payback_in_months_is_converted():
    record = _translucent()
    assert not any("payback" in f for f in check_headline(record))
    assert check_agreement(record, record.model_copy(update={"payback_years": _ev(1.67, "years")})) == []


def test_step_that_misses_its_printed_result_is_a_report_flag():
    # The real translucent sheet working: 7.2 x 300 x 4.8 is 10,368, but the report prints 9,700.
    record = _translucent(
        parameters=[
            _param("kwh_day", 7.2, "kWh/day"),
            _param("days", 300, "days"),
            _param("rate", 4.8, "rs"),
        ],
        calculation_steps=[
            CalcStep(output="saving", expression="kwh_day * days * rate", stated_result=9700, unit="rs")
        ],
    )
    assert check_steps(record) == ["report: step saving: working gives 10368, report prints 9700.0"]


def test_unknown_step_name_is_an_extraction_flag():
    record = _alwar(calculation_steps=[CalcStep(output="s", expression="missing * 2")])
    assert check_steps(record)[0].startswith("extract: step s")


def test_irr_and_npv_reproduce_the_printed_cash_flows():
    assert round(irr(TRANSLUCENT_FLOWS) * 100, 1) == 33.8
    assert round(npv(0.10, TRANSLUCENT_FLOWS)) == 9809


def test_npv_the_cash_flows_do_not_support_is_a_report_flag():
    flags = check_financials(_translucent())
    assert any(f.startswith("report: NPV") for f in flags)
    assert not any("IRR" in f for f in flags)


def test_cost_items_must_sum_to_investment():
    items = [_param("equipment", 11610, "rs"), _param("other", 2322, "rs")]
    assert any("cost items" in f for f in check_headline(_translucent(cost_items=items)))
    items.append(_param("misc", 2322, "rs"))
    assert not any("cost items" in f for f in check_headline(_translucent(cost_items=items)))


def test_daily_energy_in_the_annual_field_is_flagged():
    record = _translucent(annual_energy_savings=_ev(7.2, "kWh/day"), energy_source="electricity")
    assert any("non-yearly unit" in f for f in check_headline(record))


def test_implausible_grid_factor_is_flagged():
    record = _translucent(
        annual_energy_savings=_ev(2160, "kWh/yr"),
        co2_tonnes_per_year=_ev(190, "t/yr"),
        energy_source="electricity",
    )
    assert any("kg/kWh" in f for f in check_headline(record))


def test_stray_quote_in_model_json_is_repaired():
    raw = '{"measure_title": "VFD", "technology": "vfd", "vendors": ["M/s "Semitronics""]}'
    assert parse_record(raw).technology == "vfd"


def test_conflict_in_words_is_kept_without_a_number():
    conflict = Conflict(field="unit", values=[{"value": "Kg", "page": 1}, {"value": "4,500", "page": 2}])
    assert [v.value for v in conflict.values] == [None, 4500.0]


def test_dscr_as_total_inflow_over_total_service_is_accepted():
    # Pali thermopac prints 7.96: 14.57 / 1.83, not the mean of its yearly ratios (8.83).
    rows = [
        YearRow(year=1, net_cash_inflow=9.57, interest=0.5, principal=0.33, dscr=13.36),
        YearRow(year=2, net_cash_inflow=5.0, interest=0.5, principal=0.5, dscr=4.3),
    ]
    assert not any("DSCR" in f for f in check_financials(_translucent(dscr=_ev(7.96, "ratio"), yearly=rows)))


def test_total_row_copied_as_a_cost_item_does_not_double_the_sum():
    items = [
        _param("equipment", 1.5, "lakh"),
        _param("erection", 0.25, "lakh"),
        _param("total", 1.75, "lakh"),
    ]
    record = _alwar(investment=_ev(1.75, "lakh"), cost_items=items)
    assert not any("cost items" in f for f in check_headline(record))


def test_payback_range_check_uses_years():
    record = _translucent(payback_years=_ev(42, "months"))
    assert not any("plausible" in f for f in check_headline(record))


def test_printed_rounding_is_not_a_report_error():
    record = _alwar(
        annual_savings=_ev(46.43, "lakh"),
        parameters=[_param("kg_hr", 184.25, "kg/hr")],
        calculation_steps=[
            CalcStep(output="t_hr", expression="kg_hr / 1000", stated_result=0.18),
            CalcStep(
                output="saving", expression="t_hr * 257.9", stated_result=46.43, unit="Rs. In lakhs/year"
            ),
            CalcStep(output="payback", expression="125 / saving", stated_result=2.69, unit="years"),
        ],
    )
    assert check_steps(record) == []


def test_salvage_value_explains_the_npv():
    # Bangalore CNC: printed flows give 41.23 lakh at 10%; salvage of 34.65 in year 10 reaches 54.59.
    flows = [25.19, 22.18, 17.84, 17.48, 17.08, 16.64, 16.16, 15.69, 15.47, 15.29]
    record = _alwar(
        investment=_ev(73.41, "lakh"),
        npv=_ev(54.59, "lakh"),
        irr_pct=_ev(25.3, "%"),
        salvage_value=34.65,
        assumptions=FinancialAssumptions(discount_rate_pct=_ev(10, "%")),
        yearly=[YearRow(year=i, net_cash_inflow=f) for i, f in enumerate(flows, start=1)],
    )
    assert not any("NPV" in f or "IRR" in f for f in check_financials(record))


def test_blank_forms_are_trimmed_but_page_numbers_and_dscr_survive():
    pages = ["Project cost 5", "PART B: Technical Information", "SRIJAN form\nAv. DSCR 1.34"]
    text = render_for_llm(pages)
    assert "<<<PAGE 2>>>" not in text
    assert "<<<PAGE 1>>>" in text and "<<<PAGE 3>>>" in text


def test_printed_page_number_citation_is_corrected():
    record = _alwar(
        investment=None,
        annual_savings=None,
        payback_years=None,
        parameters=[Parameter(name="temp", value=950, unit="C", quote="Flue gas temperature 950", page=1)],
    )
    pages = ["cover", "kiln runs at 950 in this table of flue gas temperature readings", "price 950"]
    relocate_citations(record, pages)
    assert record.parameters[0].page == 2
    assert check_evidence(record, pages) == []


def test_invented_value_still_gets_flagged():
    record = _alwar(investment=_ev(9.9, "lakh"), annual_savings=None, payback_years=None)
    relocate_citations(record, ["nothing", "here"])
    assert any("found nowhere" in f for f in check_evidence(record, ["nothing", "here"]))


def _cost(name, value, page=1):
    return Parameter(name=name, value=value, unit="rs", quote=str(value), page=page, role="cost")


def test_main_equipment_line_is_not_mistaken_for_a_total():
    # Bangalore CNC gear hobbing DPR: the machine alone is within 1% of the investment.
    items = [
        _cost("cnc_gear_hobbing_machine", 22_400_000),
        _cost("civil_work", 55_000),
        _cost("electrical", 45_000),
    ]
    record = _alwar(investment=_ev(225, "lakh"), cost_items=items)
    assert not any("cost items" in f for f in check_headline(record))


def test_cost_table_repeated_in_an_annexure_is_not_double_counted():
    items = [
        _cost("motor", 158_000),
        _cost("taxes", 30_000),
        _cost("total", 188_000),
        _cost("annex_motor", 173_000, page=9),
    ]
    record = _alwar(investment=_ev(1.88, "lakh"), cost_items=items)
    assert not any("cost items" in f for f in check_headline(record))


def test_cost_table_that_disagrees_with_the_headline_is_a_report_flag():
    # Alwar 40 hp kolhu motor DPR: the table totals 0.85 lakh, the headline says 1.07 lakh.
    items = [_cost("motor", 77_000), _cost("taxes", 3_100), _cost("panel", 5_000)]
    record = _alwar(investment=_ev(1.07, "lakh"), cost_items=items)
    assert "report: cost items sum to 85100, investment is 107000" in check_headline(record)


def test_working_may_use_headline_field_names():
    steps = [CalcStep(output="payback", expression="investment / annual_savings", stated_result=2.18)]
    record = _alwar(calculation_steps=steps)
    assert not any("could not evaluate" in f for f in check_steps(record))


def test_dscr_as_total_earnings_over_total_debt_service_is_accepted():
    rows = [
        YearRow(year=1, pat=2.0, book_depreciation=1.0, interest=1.0, principal=1.0),
        YearRow(year=2, pat=3.0, book_depreciation=1.0, interest=0.5, principal=2.0),
        YearRow(year=3, pat=4.0, book_depreciation=1.0),
    ]
    # (4 + 4.5) / (2 + 2.5) = 1.89; the yearly mean (2.0 and 1.8) would be 1.9.
    record = _translucent(yearly=rows, dscr=_ev(1.89, "ratio"), npv=None, irr_pct=None)
    assert not any("DSCR" in f for f in check_financials(record))
