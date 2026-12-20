"""Renders an AuditReport in Streamlit: ranked measures, each with where every input came from, the
calculation and finance traces, and the cases it cites, so a reader can check every number."""

import streamlit as st
from contracts import AuditReport, CaseChunk, Measure

# How each input-source prefix reads to an auditor (see agent/sources.py).
SOURCE_KINDS = {
    "unit": "the unit's own data",
    "run": "an earlier calculation",
    "derived": "computed from the unit's data",
    "case": "borrowed from a precedent (confirm on site)",
    "constant": "standard constant or assumption",
}


def rupees(value: float | None) -> str:
    if value is None:
        return "n/a"
    if abs(value) >= 1e7:
        return f"₹{value / 1e7:.2f} crore"
    if abs(value) >= 1e5:
        return f"₹{value / 1e5:.2f} lakh"
    return f"₹{value:,.0f}"


def number(value: float | None, digits: int = 1, suffix: str = "") -> str:
    return "n/a" if value is None else f"{value:,.{digits}f}{suffix}"


def render_report(report: AuditReport) -> None:
    st.header(f"Audit report: {report.unit_name}")
    if report.measures:
        total = sum(m.annual_savings_value or 0 for m in report.measures)
        investment = sum(m.investment or 0 for m in report.measures)
        cols = st.columns(3)
        cols[0].metric("Measures", len(report.measures))
        cols[1].metric("Annual savings", rupees(total))
        cols[2].metric("Investment (where known)", rupees(investment) if investment else "n/a")
    else:
        st.info("No measures proposed.")

    for rank, measure in enumerate(report.measures, 1):
        _render_measure(rank, measure)

    if report.notes:
        st.subheader("Auditor notes")
        st.caption("Opportunities the agent found but could not quantify from the data and precedents.")
        for note in report.notes:
            st.markdown(f"- {note}")


def _render_measure(rank: int, measure: Measure) -> None:
    with st.expander(
        f"{rank}. {measure.title} — {rupees(measure.annual_savings_value)}/yr", expanded=rank == 1
    ):
        st.write(measure.description)
        st.caption(f"Family: {measure.technology} · calculator: {measure.calculator_name or 'n/a'}")

        cols = st.columns(4)
        cols[0].metric("Investment", rupees(measure.investment))
        cols[1].metric("Payback", number(measure.payback_years, 2, " yr"))
        cols[2].metric("IRR", number(measure.irr * 100 if measure.irr is not None else None, 1, "%"))
        cols[3].metric("CO₂ saved", number(measure.co2_savings_tonnes_per_year, 1, " t/yr"))

        if measure.missing_inputs:
            st.warning("To confirm on site: " + "; ".join(measure.missing_inputs))

        if measure.calculation:
            st.markdown("**Inputs and where they came from**")
            st.table(
                [
                    {
                        "input": name,
                        "value": value,
                        "source": measure.input_sources.get(name, ""),
                        "meaning": SOURCE_KINDS.get(
                            measure.input_sources.get(name, "").partition(":")[0], ""
                        ),
                    }
                    for name, value in measure.calculation.inputs.items()
                ]
            )
            st.markdown("**Calculation**")
            st.code("\n".join(measure.calculation.trace), language=None)
        if measure.finance:
            st.markdown("**Finance**")
            st.code("\n".join(measure.finance.trace), language=None)

        if measure.cited_cases:
            st.markdown("**Precedents cited**")
            for case in measure.cited_cases:
                _render_case(case)


def _render_case(case: CaseChunk) -> None:
    if case.source_type == "web":
        st.markdown(f"- 🌐 [{case.source_document or case.source_id}]({case.source_id})")
        st.caption(case.text)
        return
    pages = f", pages {', '.join(map(str, case.source_pages))}" if case.source_pages else ""
    st.markdown(f"- **{case.source_type.upper()}** · {case.cluster} · `{case.source_id}`{pages}")
    st.caption(case.text.splitlines()[0] if case.text else "")
