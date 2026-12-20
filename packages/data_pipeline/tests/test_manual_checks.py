from data_pipeline.extraction.manual_checks import check_manual
from data_pipeline.extraction.manual_schema import ManualExtraction
from data_pipeline.extraction.pdf_text import is_manual_content

# Figures from the Alwar oil mills manual's techno-economics table (PDF page 100).
PAGE = """5.1.3 SUMMARY OF TECHNO ECONOMICS
1  Installation of Eco Ventilator     10.91   2.34   3
8  Installation of APFC               10.2    9.1    11
   Total                              21.11   11.44"""


def _ev(value, unit, page=1):
    return {"value": value, "unit": unit, "quote": str(value), "page": page}


def _manual(**overrides):
    data = {
        "measures": [
            {
                "title": "Eco ventilator",
                "technology": "eco_ventilator",
                "annual_savings": _ev(10.91, "lakh"),
                "investment": _ev(2.34, "lakh"),
                "payback": _ev(3, "months"),
                "in_summary_table": True,
            },
            {
                "title": "APFC",
                "technology": "apfc",
                "annual_savings": _ev(10.2, "lakh"),
                "investment": _ev(9.1, "lakh"),
                "payback": _ev(11, "months"),
                "in_summary_table": True,
            },
        ],
        "total_savings": _ev(21.11, "lakh"),
    }
    data.update(overrides)
    return ManualExtraction.model_validate(data)


def test_consistent_summary_table_has_no_flags():
    assert check_manual(_manual(), [PAGE]) == []


def test_summary_that_does_not_add_up_is_a_report_flag():
    flags = check_manual(_manual(total_savings=_ev(95.76, "lakh")), [PAGE + "\n95.76"])
    assert any(f.startswith("report: summary savings add to") for f in flags)


def test_payback_mismatch_is_labelled_with_the_measure():
    record = _manual()
    record.measures[1].payback.value = 30
    flags = check_manual(record, [PAGE + " 30"])
    assert flags == ["report: m2 'APFC': payback stated 2.50y, investment/savings gives 0.89y"]


def test_value_missing_from_page_is_an_extract_flag():
    record = _manual()
    record.measures[0].investment.value = 3.34
    assert any(f.startswith("extract: m1:investment") for f in check_manual(record, [PAGE]))


def test_measure_without_working_is_not_flagged():
    assert not any("calculation steps" in f for f in check_manual(_manual(), [PAGE]))


def test_manual_page_filter_keeps_tables_and_drops_prose():
    assert is_manual_content(PAGE)
    assert not is_manual_content(
        "Power factor is the ratio of actual power to apparent power.\nPage 65 of 118"
    )


def test_spend_ledger_adds_to_the_current_total(tmp_path):
    from data_pipeline.extraction.run import _add_spend, _load_spend

    ledger = tmp_path / "spend.json"
    _add_spend(ledger, 0.5)
    _add_spend(ledger, 0.25)
    assert _load_spend(ledger) == 0.75
