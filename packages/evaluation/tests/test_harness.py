import calculators
import pytest
from contracts import AuditReport, CalcResult, Measure
from evaluation.harness import run_harness
from loco_fixtures import FakeLLM, records, units

CLUSTERS = ["a", "b", "c"]


def test_dprs_only_runs_most_popular_and_explains_why():
    result = run_harness(records(), CLUSTERS)
    assert list(result.task1) == ["most_popular", "oracle"]
    assert result.task3 == {}
    assert any("--units" in n for n in result.notes)
    assert any("cluster c: ['compressed_air'] never appear" in n for n in result.notes)


def test_with_units_most_popular_recall_and_ci():
    result = run_harness(records(), CLUSTERS, units=units())
    row = result.task1["most_popular"]
    assert row["recall@3"] == pytest.approx(5 / 6)
    assert row["clusters"] == 3
    assert row["recall@3_ci_low"] <= row["recall@3"] <= row["recall@3_ci_high"]
    assert result.task3["most_popular"]["recall@3"] == pytest.approx(5 / 6)


def test_pipeline_not_implemented_is_skipped_with_note():
    def pipeline(unit, exclude_cluster):
        raise NotImplementedError("agent not built")

    result = run_harness(records(), CLUSTERS, units=units(), pipeline=pipeline)
    assert "pipeline" not in result.task1 and "pipeline" not in result.task3
    assert {"most_popular", "nearest_cluster_copy", "trained_classifier"} <= set(result.task1)
    assert any(n.startswith("pipeline: not available yet") for n in result.notes)


def test_fake_pipeline_scores_and_flags_unsupported_claims():
    calc = CalcResult(
        calculator_name="efficient_motor_calc", inputs={}, outputs={"annual_cost_savings": 110_000}, trace=[]
    )

    def pipeline(unit, exclude_cluster):
        return AuditReport(
            unit_name=unit.unit_name,
            measures=[
                Measure(
                    title="m",
                    technology="efficient_motor",
                    description="",
                    annual_savings_value=110_000,
                    calculation=calc,
                ),
                Measure(title="b", technology="boiler_thermal", description="", annual_savings_value=999),
                Measure(title="p", technology="pump", description="", missing_inputs=["flow"]),
            ],
        )

    result = run_harness(records(), CLUSTERS, units=units(), pipeline=pipeline)
    assert result.task1["pipeline"]["recall@3"] == pytest.approx(5 / 6)
    assert result.task3["pipeline"]["unsupported_claim_rate"] == 0.5


def test_task2_calculators_with_fake_run(monkeypatch):
    def fake(name, inputs):
        savings = inputs["expert_savings"] * 1.05
        return CalcResult(
            calculator_name=name, inputs=inputs, outputs={"annual_cost_savings": savings}, trace=[]
        )

    monkeypatch.setattr(calculators, "run", fake)
    row = run_harness(records(), CLUSTERS).task2["calculators"]
    assert row["coverage"] == 1.0
    assert row["within_10pct"] == 1.0
    assert row["mape"] == pytest.approx(0.05)
    # compressed_air: 150000 / 52500 = 2.86 -> "2-3 yr", but the DPR says 3.0 -> ">3 yr".
    assert row["payback_class_agreement"] == pytest.approx(5 / 6)


def test_task2_calculator_value_errors_are_misses_with_notes(monkeypatch):
    def fake(name, inputs):
        raise ValueError("missing required inputs")

    monkeypatch.setattr(calculators, "run", fake)
    result = run_harness(records(), CLUSTERS)
    assert result.task2["calculators"]["coverage"] == 0
    assert sum(n.startswith("calculators: ") for n in result.notes) == 6


def test_llm_baselines_may_name_technologies_unseen_in_training():
    llm = FakeLLM('[{"technology": "compressed_air"}]')
    row = run_harness(records(), CLUSTERS, units=units(), llm=llm).task1["closed_book_llm"]
    # Folds a and b: wrong guess (0). Fold c: compressed_air is right though no training cluster has it (0.5).
    assert row["recall@3"] == pytest.approx(1 / 6)


def test_task2_leaves_out_of_scope_and_incomplete_dprs_unscored():
    data = records()
    data[0] = data[0].model_copy(update={"calculator_status": "out_of_scope"})
    data[2] = data[2].model_copy(update={"calculator_status": "incomplete"})
    result = run_harness(data, CLUSTERS)
    assert result.task2["copy_median_savings"]["dprs"] == 4
    assert "task 2: 1 DPRs excluded as out_of_scope" in result.notes


def test_task1_has_normalised_recall_and_an_oracle_ceiling_row():
    result = run_harness(records(), CLUSTERS, units=units(), k=1)
    oracle = result.task1["oracle"]
    # Every fixture cluster has two measures, so with k=1 the best possible recall is 1/2.
    assert oracle["recall@1"] == 0.5 and oracle["normalised_recall@1"] == 1.0
    assert "oracle" not in result.task3
    for method, row in result.task1.items():
        assert row["recall@1"] <= oracle["recall@1"]
        assert row["normalised_recall@1"] == pytest.approx(2 * row["recall@1"]), method
        low, high = row["normalised_recall@1_ci_low"], row["normalised_recall@1_ci_high"]
        assert low <= row["normalised_recall@1"] <= high


def test_comparisons_carry_permutation_and_holm_p_values():
    result = run_harness(records(), CLUSTERS, units=units())
    row = result.task1["nearest_cluster_copy"]
    assert {"recall@3_vs_popular_sign_flip_p", "recall@3_vs_popular_holm_p"} <= set(row)
    assert row["recall@3_vs_popular_holm_p"] >= row["recall@3_vs_popular_sign_flip_p"]
    # most_popular is the baseline and the oracle is a ceiling, not a method: neither is compared.
    for method in ("most_popular", "oracle"):
        assert not any("_vs_" in key for key in result.task1[method])


def test_pipeline_is_also_compared_with_the_trained_classifier():
    def pipeline(unit, exclude_cluster):
        return AuditReport(
            unit_name=unit.unit_name,
            measures=[Measure(title="m", technology="motor", description="")],
        )

    task1 = run_harness(records(), CLUSTERS, units=units(), pipeline=pipeline).task1
    row, classifier = task1["pipeline"], task1["trained_classifier"]
    assert row["recall@3_vs_classifier"] == pytest.approx(row["recall@3"] - classifier["recall@3"])
    assert 0 <= row["recall@3_vs_classifier_sign_flip_p"] <= 1
    assert row["recall@3_vs_classifier_ci_low"] <= row["recall@3_vs_classifier_ci_high"]
    assert "recall@3_vs_classifier" not in classifier
    assert "recall@3_vs_popular_holm_p" in row


def test_task2_also_scores_only_self_consistent_expert_reports():
    recs = records()
    recs[0] = recs[0].model_copy(update={"flags": ["report: payback recomputes to 2.1, report states 1.5"]})
    row = run_harness(recs, CLUSTERS).task2["copy_median_savings"]
    assert row["consistent_dprs"] == 5
    assert 0 <= row["within_10pct_consistent"] <= 1
    assert 0 <= row["within_25pct_consistent"] <= 1
    assert 0 <= row["payback_class_agreement_consistent"] <= 1


def testreport_inconsistent_means_any_report_flag():
    from evaluation.harness import report_inconsistent

    record = records()[0]
    assert not report_inconsistent(record)
    assert not report_inconsistent(record.model_copy(update={"flags": ["evidence: page 3 not found"]}))
    assert report_inconsistent(record.model_copy(update={"flags": ["report: NPV recomputes to 8621"]}))


def test_handover_dprs_have_121_inconsistent_of_277():
    from pathlib import Path

    from contracts import DPRRecord
    from evaluation.harness import report_inconsistent
    from shared import read_jsonl

    path = Path(__file__).resolve().parents[2] / "data_pipeline" / "data" / "handover" / "dpr_records.jsonl"
    dprs = read_jsonl(path, DPRRecord)
    assert len(dprs) == 277
    assert sum(report_inconsistent(d) for d in dprs) == 121


def test_a_pipeline_ranking_is_scored_as_agent_shortlist_on_task1_only():
    calls = []

    def pipeline(unit, exclude_cluster):
        calls.append(exclude_cluster)
        report = AuditReport(
            unit_name=unit.unit_name,
            measures=[Measure(title="m", technology="efficient_motor", description="")],
        )
        return report, ["efficient_motor", "boiler_thermal", "compressed_air", "pump"]

    result = run_harness(records(), CLUSTERS, units=units(), pipeline=pipeline)
    assert calls == CLUSTERS  # one agent run per fold serves both rows
    assert {"pipeline", "agent_shortlist"} <= set(result.task1)
    assert "agent_shortlist" not in result.task3
    assert result.task1["oracle"]["r_precision"] == 1.0
    shortlist = result.task1["agent_shortlist"]
    assert shortlist["r_precision"] >= result.task1["pipeline"]["r_precision"]
    assert "r_precision_vs_classifier" in shortlist


def test_a_pipeline_without_a_ranking_has_no_shortlist_row():
    def pipeline(unit, exclude_cluster):
        return AuditReport(unit_name=unit.unit_name, measures=[])

    result = run_harness(records(), CLUSTERS, units=units(), pipeline=pipeline)
    assert "pipeline" in result.task1 and "agent_shortlist" not in result.task1
