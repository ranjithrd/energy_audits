"""Thin HTTP client for the Agent's FastAPI service — the App never imports the
agent package directly, so the two can be deployed and iterated on independently."""

import httpx
from contracts import AuditReport, UnitBaseline


class AgentClient:
    def __init__(self, base_url: str = "http://localhost:8000") -> None:
        self._base_url = base_url.rstrip("/")

    def audit(self, unit: UnitBaseline, exclude_cluster: str | None = None) -> AuditReport:
        response = httpx.post(
            f"{self._base_url}/audit",
            json={"unit": unit.model_dump(), "exclude_cluster": exclude_cluster},
            timeout=600.0,  # a live audit is a 1-2 minute tool loop
        )
        response.raise_for_status()
        return AuditReport.model_validate(response.json())
