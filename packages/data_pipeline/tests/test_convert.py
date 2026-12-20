from pathlib import Path

from data_pipeline.extraction.convert import to_dpr_record, to_manual_measures
from data_pipeline.extraction.manual_schema import ManualExtraction
from data_pipeline.extraction.schema import Evidence, ExtractedDPR, Parameter


def _ev(value, unit, page=3):
    return Evidence(value=value, unit=unit, quote=str(value), page=page)


def test_dpr_record_is_in_rupees_years_and_fractions():
    record = ExtractedDPR(
        measure_title="Translucent sheets",
        technology="translucent_sheet",
        investment=_ev(0.16254, "lakh"),
        annual_savings=_ev(9700, "rs"),
        payback_years=_ev(20, "months"),
        irr_pct=_ev(33.5, "%"),
        parameters=[Parameter(name="lamp_w", value=40, unit="W", quote="40 W", page=12, role="baseline")],
    )
    out = to_dpr_record(
        record,
        Path("dprs/Alwar_oil_mills_cluster/Translucent.pdf"),
        "Alwar_oil_mills_cluster",
        "lighting",
        [],
    )
    assert out.investment == 16254
    assert round(out.payback_years, 4) == round(20 / 12, 4)
    assert out.irr == 0.335
    assert out.baseline_fields == {"lamp_w": 40}
    assert out.inputs[0].page == 12
    assert out.dpr_id == "dpr-alwar-oil-mills-cluster-translucent"


def test_manual_flags_stay_with_their_own_measure():
    record = ManualExtraction.model_validate(
        {
            "measures": [
                {
                    "title": "Eco ventilator",
                    "technology": "fan",
                    "annual_savings": _ev(10.91, "lakh").model_dump(),
                },
                {"title": "APFC", "technology": "apfc", "annual_savings": _ev(10.2, "lakh").model_dump()},
            ]
        }
    )
    flags = [
        "report: m2 'APFC': payback stated 2.50y, investment/savings gives 0.89y",
        "extract: m1:investment: value 3.3 not on page 3 (found nowhere)",
        "note: extracted from OCR; check every figure against the scanned page",
    ]
    first, second = to_manual_measures(
        record, Path("m/Alwar/a.pdf"), "Alwar", ["fan_blower", "power_factor"], flags
    )
    assert first.annual_savings_inr == 1_091_000
    assert first.flags == [flags[1], flags[2]]
    assert second.flags == [flags[0], flags[2]]
