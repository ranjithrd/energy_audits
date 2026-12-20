import httpx
from app.agent_client import AgentClient
from contracts import AuditReport, UnitBaseline


def test_audit_posts_unit_and_parses_report(monkeypatch):
    unit = UnitBaseline(unit_name="Oil Mill Co", sector="food_processing", cluster="pali")
    report = AuditReport(unit_name="Oil Mill Co")
    captured = {}

    def fake_post(url, json, timeout):
        captured["url"] = url
        captured["json"] = json
        return httpx.Response(200, json=report.model_dump(), request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)

    result = AgentClient(base_url="http://localhost:8000").audit(unit, exclude_cluster="pali")

    assert captured["url"] == "http://localhost:8000/audit"
    assert captured["json"]["exclude_cluster"] == "pali"
    assert result == report
