import json
import os
from pathlib import Path

import pytest
from agent.api import app
from contracts import AuditReport, UnitBaseline
from fastapi.testclient import TestClient

client = TestClient(app)

SAMPLE_UNIT = Path(__file__).parents[3] / "sample_data" / "unit_baseline_sample.json"


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# Paid and needs the built search index, so it runs only when asked for explicitly, never in a plain
# `cli.py check` that happens to have the API key in .env. The offline equivalent is test_agent_offline.py.
@pytest.mark.skipif(
    not (os.environ.get("AGENT_LIVE_TEST") and os.environ.get("OPENROUTER_API_KEY")),
    reason="set AGENT_LIVE_TEST=1 and OPENROUTER_API_KEY to run the paid end-to-end audit",
)
def test_audit_runs_end_to_end_on_sample_unit():
    unit_data = json.loads(SAMPLE_UNIT.read_text())
    unit = UnitBaseline.model_validate(unit_data)

    response = client.post("/audit", json={"unit": unit_data})
    assert response.status_code == 200, response.text
    report = AuditReport.model_validate(response.json())

    assert report.unit_name == unit.unit_name
    assert report.measures or report.notes, "the agent neither proposed a measure nor said why not"
    for measure in report.measures:
        # Every number must be the calculator's own, not something the model wrote.
        assert measure.calculation is not None
        assert measure.annual_savings_value == measure.calculation.outputs["annual_cost_savings"]
        if measure.finance is not None:
            assert measure.investment == measure.finance.inputs.get("investment")
            assert measure.payback_years == measure.finance.outputs.get("payback_years")
        else:
            assert measure.investment is None and measure.payback_years is None
    savings = [m.annual_savings_value or 0 for m in report.measures]
    assert savings == sorted(savings, reverse=True)
