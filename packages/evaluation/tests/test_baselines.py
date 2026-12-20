from pathlib import Path

import calculators
from contracts import DPRRecord, EnergyBill, UnitBaseline
from evaluation.baselines import (
    closed_book_llm_baseline,
    copy_median_savings,
    llm_arithmetic_baseline,
    llm_arithmetic_for_record,
    most_popular_baseline,
    nearest_cluster_copy_baseline,
    trained_classifier_baseline,
)
from evaluation.profiles import (
    ALTERNATIVE_CALCULATORS,
    NON_MEASURE_CALCULATORS,
    TECHNOLOGY_CALCULATORS,
    equipment_technologies,
)
from loco_fixtures import FakeLLM, record, records, unit, units
from shared import read_jsonl

ROOT = Path(__file__).resolve().parents[3]


def test_equipment_mapping_normalises_and_maps_compressor():
    assert equipment_technologies(unit("x", " Air Compressor ", "Efficient_Motor", "boiler_thermal")) == {
        "compressed_air",
        "efficient_motor",
        "boiler_thermal",
    }


def test_most_popular_order_and_median_prototype():
    ranked = most_popular_baseline(records())
    assert [r.technology for r in ranked] == ["efficient_motor", "boiler_thermal", "compressed_air"]
    motor = ranked[0]
    assert motor.annual_savings_value == 110_000
    assert motor.cluster == "baseline"
    assert motor.source_document == "baseline:most_popular"
    assert motor.calculator_name == "efficient_motor_calc"


def test_copy_median_savings_uses_same_technology_prototype():
    train = [r for r in records() if r.cluster != "c"]
    assert copy_median_savings(record("c", "boiler_thermal", 1), train).annual_savings_value == 210_000
    assert copy_median_savings(record("c", "compressed_air", 1), train) is None


def test_nearest_cluster_copy_picks_most_similar_cluster():
    ranked = nearest_cluster_copy_baseline(unit("x", "efficient_motor", "compressor"), records())
    assert {r.technology for r in ranked} == {"efficient_motor", "compressed_air"}


def test_classifier_ranks_owned_equipment_first():
    train = [r for r in records() if r.cluster != "c"]
    u = units()
    ranked = trained_classifier_baseline(u["c"], train, {"a": u["a"], "b": u["b"]})
    assert [r.technology for r in ranked] == ["efficient_motor", "boiler_thermal"]


def _unit_with_bills() -> UnitBaseline:
    u = unit("x", "efficient_motor")
    u.energy_bills = [EnergyBill(month="2024-01", electricity_kwh=987654)]
    return u


def test_closed_book_filters_and_lowercases_and_excludes_bills():
    llm = FakeLLM('Sure: [{"technology": "Efficient_Motor"}, {"technology": "laser"}, "junk", {"x": 1}] done')
    ranked = closed_book_llm_baseline(_unit_with_bills(), llm, ["efficient_motor", "boiler_thermal"])
    assert [r.technology for r in ranked] == ["efficient_motor"]
    assert ranked[0].calculator_name == "none"
    assert "987654" not in llm.prompts[0]


def test_llm_parsing_returns_empty_on_bad_output():
    assert closed_book_llm_baseline(unit("x"), FakeLLM("no list here"), ["efficient_motor"]) == []
    assert closed_book_llm_baseline(unit("x"), FakeLLM("[not json"), ["efficient_motor"]) == []


def test_llm_arithmetic_keeps_only_real_numbers():
    llm = FakeLLM(
        '[{"technology": "efficient_motor", "annual_savings_value": 5000, '
        '"investment": "lots", "payback_years": true}]'
    )
    [measure] = llm_arithmetic_baseline(unit("x"), llm, ["efficient_motor"])
    assert measure.annual_savings_value == 5000
    assert measure.investment is None and measure.payback_years is None


def test_llm_arithmetic_for_record_reads_stated_numbers():
    llm = FakeLLM(
        '[{"technology": "efficient_motor", "annual_savings_value": 90000, '
        '"investment": 150000, "payback_years": 1.7}]'
    )
    measure = llm_arithmetic_for_record(record("a", "efficient_motor", 100_000), llm)
    assert (measure.annual_savings_value, measure.investment, measure.payback_years) == (90000, 150000, 1.7)
    assert '"expert_savings": 100000' in llm.prompts[0]
    assert llm_arithmetic_for_record(record("a", "efficient_motor", 1), FakeLLM("[]")) is None


def test_technology_vocabulary_names_registered_calculators():
    registered = {spec.name for spec in calculators.list_specs()}
    assert set(TECHNOLOGY_CALCULATORS.values()) <= registered


def test_every_registered_calculator_is_classified():
    # A newly added calculator fails here until someone adds it to the vocabulary or the non-measure set.
    registered = {spec.name for spec in calculators.list_specs()}
    classified = set(TECHNOLOGY_CALCULATORS.values()) | NON_MEASURE_CALCULATORS | ALTERNATIVE_CALCULATORS
    assert registered == classified


def test_sample_dpr_technologies_are_in_vocabulary():
    dprs = read_jsonl(ROOT / "sample_data" / "dprs" / "sample_dprs.jsonl", DPRRecord)
    assert {r.technology for r in dprs} <= set(TECHNOLOGY_CALCULATORS)
