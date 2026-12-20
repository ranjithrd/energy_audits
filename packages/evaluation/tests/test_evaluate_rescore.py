import json

import pytest
from contracts import AuditReport, Measure
from evaluation.evaluate import rescore
from loco_fixtures import records, units


def _run_dir(tmp_path):
    """A tiny committed-style cluster run: one saved agent report per held-out cluster."""
    ranked = {
        "a": ["efficient_motor", "pump"],
        "b": ["boiler_thermal", "efficient_motor"],
        "c": ["insulation"],
    }
    reports = tmp_path / "run" / "agent_reports"
    reports.mkdir(parents=True)
    for cluster, unit in units().items():
        report = AuditReport(
            unit_name=unit.unit_name,
            measures=[Measure(title=t, technology=t, description="") for t in ranked[cluster]],
        )
        (reports / f"{cluster}.json").write_text(
            json.dumps({"unit": unit.model_dump(), "report": report.model_dump()}, default=str)
        )
    baselines = tmp_path / "baselines"
    baselines.mkdir()
    rows = [
        {"cluster": c, "method": "closed_book_llm", "ranked": r, "relevant": []}
        for c, r in {
            "a": ["efficient_motor", "boiler_thermal"],
            "b": ["pump"],
            "c": ["efficient_motor"],
        }.items()
    ]
    rows.append({"cluster": "a", "method": "most_popular", "ranked": ["pump"], "relevant": []})
    (baselines / "results.json").write_text(json.dumps({"task1_rows": rows}))
    return tmp_path / "run", baselines


def test_rescoring_a_fixture_run_reproduces_its_known_numbers(tmp_path):
    run_dir, baselines = _run_dir(tmp_path)
    result = rescore(run_dir, records(), baselines)
    # Expert measures per fixture cluster: a, b = motor + boiler; c = motor + compressed air.
    pipeline = result.task1["pipeline"]
    assert pipeline["recall@3"] == pytest.approx((1 / 2 + 2 / 2 + 0) / 3)
    assert pipeline["normalised_recall@3"] == pytest.approx(pipeline["recall@3"])  # |relevant| < k
    assert result.task1["oracle"]["recall@3"] == 1.0
    # The paid baseline is replayed from its saved rankings for Task 1 only...
    assert result.task1["closed_book_llm"]["recall@3"] == pytest.approx((2 / 2 + 0 + 1 / 2) / 3)
    assert "closed_book_llm" not in result.task3
    # ...while free baselines rerun rather than being replayed.
    assert result.task1["most_popular"]["recall@3"] == pytest.approx(5 / 6)
    assert result.task3["pipeline"]["unsupported_claim_rate"] is None
    assert "recall@3_vs_classifier" in pipeline
