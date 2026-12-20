"""Reading the user's own data into a baseline, and their replies into readings, with a scripted model."""

import io
import json

import pytest
from agent.intake import extract_baseline, gaps, read_answers, read_file
from contracts import UnitBaseline
from shared import ScriptedLLMClient

SOURCE = "Oil mill in Alwar. Two expellers, each 37 kW, runs 3000 hours a year. We pay Rs 7.5 per unit."
BASELINE = {
    "unit_name": "Alwar mill",
    "sector": "edible oil",
    "cluster": "alwar",
    "equipment": [
        {"name": "Expeller motor", "type": "motor", "nameplate_kw": 37, "operating_hours_per_year": 3000}
    ],
    "tariffs": [{"utility": "", "energy_rate_per_kwh": 7.5}],
}


def test_baseline_keeps_the_users_numbers_and_flags_invented_ones():
    invented = json.loads(json.dumps(BASELINE))
    invented["equipment"][0]["age_years"] = 12  # not in what the user wrote
    draft = extract_baseline(ScriptedLLMClient([], [json.dumps(invented)]), [SOURCE], "Alwar mill")
    assert draft.unit.equipment[0].nameplate_kw == 37
    assert draft.unverified == ["Expeller motor: age 12 years"]
    assert draft.critical == []
    assert draft.helpful  # no bills or measurements yet


def test_gaps_rank_the_largest_equipment_first():
    unit = UnitBaseline.model_validate(
        {
            "unit_name": "x", "sector": "", "cluster": "",
            "equipment": [{"name": "Pump", "type": "pump", "nameplate_kw": 5}, {"name": "Boiler", "type": "boiler", "nameplate_kw": 300}],  # noqa: E501
        }
    )  # fmt: skip
    critical, _ = gaps(unit)
    assert critical[0].startswith("Electricity price")
    assert critical[1] == "Operating hours per year of Boiler"


def test_answers_drop_numbers_the_owner_did_not_give():
    reply = '{"readings": [{"parameter": "boiler hours", "value": 6000, "unit": "h/yr"}, {"parameter": "load", "value": 80, "unit": "%"}]}'  # fmt: skip  # noqa: E501
    readings = read_answers(
        ScriptedLLMClient([], [reply]), ["Boiler hours?"], "It runs about 6,000 hours a year."
    )
    assert [(r.parameter, r.value) for r in readings] == [("boiler hours", 6000.0)]


def test_read_file_formats():
    assert "kWh" in read_file("bills.csv", b"month,kWh\nJan,1200\n")
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    book.active.append(["Equipment", "kW"])
    book.active.append(["Compressor", 22])
    buf = io.BytesIO()
    book.save(buf)
    assert "Compressor,22" in read_file("list.xlsx", buf.getvalue())
    with pytest.raises(ValueError, match="CSV, XLSX"):
        read_file("photo.jpg", b"")
