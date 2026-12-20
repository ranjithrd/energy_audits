"""The demo app: input form -> report view -> calculation trace.

Run with: uv run streamlit run packages/app/src/app/streamlit_app.py

Until the Agent service is up, "Load sample report" renders a canned AuditReport so
this page is demoable from day 1 (per the plan's "Done when": app shows a full report
from sample JSON).
"""

import json
from pathlib import Path

import streamlit as st
from contracts import AuditReport, UnitBaseline

from app.agent_client import AgentClient
from app.report_view import render_report

SAMPLE_DATA_DIR = Path(__file__).resolve().parents[4] / "sample_data"


def load_sample_unit() -> UnitBaseline:
    data = json.loads((SAMPLE_DATA_DIR / "unit_baseline_sample.json").read_text())
    return UnitBaseline.model_validate(data)


def load_test_units() -> dict[str, str]:
    """The five test-cluster units, by cluster, as JSON text for the input box."""
    path = SAMPLE_DATA_DIR / "units" / "test_cluster_units.jsonl"
    units = [UnitBaseline.model_validate_json(line) for line in path.read_text().splitlines() if line.strip()]
    return {u.cluster: u.model_dump_json(indent=2, exclude_none=True) for u in units}


def load_sample_report() -> AuditReport:
    data = json.loads((SAMPLE_DATA_DIR / "sample_audit_report.json").read_text())
    return AuditReport.model_validate(data)


def main() -> None:
    st.set_page_config(page_title="Energy Audit Assistant", layout="wide")
    st.title("Energy Audit Assistant")

    sample_unit_text = json.dumps(
        json.loads((SAMPLE_DATA_DIR / "unit_baseline_sample.json").read_text()), indent=2
    )
    choices = {"Sample unit": sample_unit_text} | load_test_units()

    with st.sidebar:
        st.subheader("Unit input")
        choice = st.selectbox("Start from", list(choices))
        unit_json = st.text_area("UnitBaseline JSON", value=choices[choice], height=400)
        # A test-cluster unit is audited without its own cluster's cases, as in the evaluation.
        default_exclude = "" if choice == "Sample unit" else choice
        exclude_cluster = st.text_input(
            "Exclude cluster (leave-one-cluster-out; also turns off web research)", value=default_exclude
        )
        agent_url = st.text_input("Agent service URL", value="http://localhost:8000")

        run_live = st.button("Run audit via Agent")
        run_sample = st.button("Load sample report")

    if run_sample:
        render_report(load_sample_report())
    elif run_live:
        try:
            unit = UnitBaseline.model_validate_json(unit_json)
            client = AgentClient(base_url=agent_url)
            report = client.audit(unit, exclude_cluster=exclude_cluster or None)
            render_report(report)
        except Exception as exc:  # surfaced to the user, not swallowed
            st.error(f"Audit failed: {exc}")
    else:
        st.info("Choose an action in the sidebar.")


if __name__ == "__main__":
    main()
