"""Turns checked extractions into the handover contracts. Money becomes rupees, rates become
fractions and paybacks become years, so downstream code never has to read a unit string."""

import re
from pathlib import Path

from contracts import FAMILY_CALCULATOR, UNCLASSIFIED, CalcStepRecord, CitedValue, DPRRecord, ManualMeasure

from data_pipeline.extraction.checks import _rupees
from data_pipeline.extraction.manual_schema import ManualExtraction, RangeEvidence
from data_pipeline.extraction.schema import ASSUMPTION_FIELDS, Evidence, ExtractedDPR, Parameter


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _cited(name: str, ev: Evidence, role: str = "other") -> CitedValue:
    return CitedValue(
        name=name,
        value=ev.value,
        unit=ev.unit,
        role=getattr(ev, "role", role),
        page=ev.page,
        quote=ev.quote,
        value_max=getattr(ev, "value_max", None),
    )


def _steps(steps) -> list[CalcStepRecord]:
    return [
        CalcStepRecord(
            output=s.output, expression=s.expression, stated_result=s.stated_result, unit=s.unit, page=s.page
        )
        for s in steps
    ]


def _inr(ev: Evidence | None) -> float | None:
    # Lakh to rupee conversion leaves float noise (16253.999...); paise is the finest real unit.
    rupees = _rupees(ev)
    return round(rupees, 2) if rupees is not None else None


def _high_end_inr(ev: RangeEvidence | None) -> float | None:
    if ev is None or ev.value_max is None or _rupees(ev) is None:
        return None
    return round(_rupees(ev) * ev.value_max / ev.value, 2)


def _high_end_years(ev: RangeEvidence | None) -> float | None:
    if ev is None or ev.value_max is None:
        return None
    return ev.years() * ev.value_max / ev.value


def _fraction(ev: Evidence | None) -> float | None:
    return round(ev.value / 100, 6) if ev else None


def _formula(steps) -> str:
    return "\n".join(f"{s.output} = {s.expression}" for s in steps)


def _calculator(family: str) -> str:
    return FAMILY_CALCULATOR.get(family, UNCLASSIFIED)


def to_dpr_record(record: ExtractedDPR, pdf: Path, cluster: str, family: str, flags: list[str]) -> DPRRecord:
    parameters: list[Parameter] = [*record.parameters, *record.cost_items]
    inputs = [_cited(p.name, p) for p in parameters]
    for name in ASSUMPTION_FIELDS:
        ev = getattr(record.assumptions, name)
        if ev:
            inputs.append(_cited(name, ev, role="financial"))
    energy = record.annual_energy_savings
    return DPRRecord(
        dpr_id=f"dpr-{slug(cluster)}-{slug(pdf.stem)}",
        cluster=slug(cluster),
        technology=family,
        calculator_name=_calculator(family),
        baseline_fields={p.name: p.value for p in record.parameters if p.role == "baseline"},
        formula=_formula(record.calculation_steps),
        annual_savings_value=_inr(record.annual_savings),
        annual_savings_unit="INR_per_year",
        investment=_inr(record.investment),
        payback_years=record.payback_years.years() if record.payback_years else None,
        irr=_fraction(record.irr_pct),
        npv=_inr(record.npv),
        co2_savings_tonnes_per_year=record.co2_tonnes_per_year.value if record.co2_tonnes_per_year else None,
        source_document=f"{pdf.parent.name}/{pdf.name}",
        source_page=record.annual_savings.page if record.annual_savings else None,
        measure_title=record.measure_title,
        energy_source=record.energy_source,
        roi=_fraction(record.roi_pct),
        dscr=record.dscr.value if record.dscr else None,
        annual_energy_savings_value=energy.value if energy else None,
        annual_energy_savings_unit=energy.unit if energy else None,
        inputs=inputs,
        calculation_steps=_steps(record.calculation_steps),
        flags=flags,
    )


def to_manual_measures(
    record: ManualExtraction, pdf: Path, cluster: str, families: list[str], flags: list[str]
) -> list[ManualMeasure]:
    """Flags are per manual and labelled with the measure index ("m3 ..."), so each measure
    keeps only its own flags plus the manual-wide ones."""
    facts = [_cited(p.name, p) for p in record.cluster_facts]
    measures = []
    for i, (m, family) in enumerate(zip(record.measures, families, strict=True), start=1):
        own = [f for f in flags if re.search(rf": m{i}[ :]", f)]
        shared = [f for f in flags if not re.search(r": m\d+[ :]", f)]
        energy = m.annual_energy_savings
        measures.append(
            ManualMeasure(
                measure_id=f"manual-{slug(cluster)}-{i:02d}-{slug(m.title)[:40]}",
                cluster=slug(cluster),
                title=m.title,
                technology=family,
                calculator_name=_calculator(family),
                energy_source=m.energy_source,
                existing_system=m.existing_system,
                proposed_system=m.proposed_system,
                scope=m.scope,
                units_covered=m.units_covered,
                annual_savings_inr=_inr(m.annual_savings),
                annual_savings_inr_max=_high_end_inr(m.annual_savings),
                investment_inr=_inr(m.investment),
                investment_inr_max=_high_end_inr(m.investment),
                payback_years=m.payback.years() if m.payback else None,
                payback_years_max=_high_end_years(m.payback),
                annual_energy_savings_value=energy.value if energy else None,
                annual_energy_savings_unit=energy.unit if energy else None,
                inputs=facts + [_cited(p.name, p) for p in m.parameters],
                calculation_steps=_steps(m.calculation_steps),
                in_summary_table=m.in_summary_table,
                source_document=f"{pdf.parent.name}/{pdf.name}",
                source_pages=m.pages,
                flags=own + shared,
            )
        )
    return measures
