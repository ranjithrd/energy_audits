"""Automatic checks for manual extractions, reusing the DPR checks measure by measure."""

from data_pipeline.extraction.checks import (
    SUM_TOLERANCE,
    _rupees,
    check_conflicts,
    check_evidence_items,
    check_payback,
    check_working,
    relocate_evidence,
)
from data_pipeline.extraction.manual_schema import ManualExtraction
from data_pipeline.extraction.schema import RUPEE_MULTIPLIERS, Evidence

MEASURE_FIELDS = ("annual_savings", "investment", "payback", "annual_energy_savings")


def _evidence_items(record: ManualExtraction) -> list[tuple[str, Evidence]]:
    items = [(f"fact:{p.name}", p) for p in record.cluster_facts]
    items += [
        (name, getattr(record, name))
        for name in ("total_savings", "total_investment")
        if getattr(record, name)
    ]
    for i, m in enumerate(record.measures, start=1):
        items += [(f"m{i}:{name}", getattr(m, name)) for name in MEASURE_FIELDS if getattr(m, name)]
        items += [(f"m{i}:parameter:{p.name}", p) for p in m.parameters]
    return items


def relocate_manual_citations(record: ManualExtraction, pages: list[str]) -> None:
    relocate_evidence(_evidence_items(record), pages)


def check_manual(record: ManualExtraction, pages: list[str]) -> list[str]:
    flags = check_evidence_items(_evidence_items(record), pages) + check_conflicts(record.conflicts, pages)
    if not record.measures:
        flags.append("extract: no measures extracted")
    for i, m in enumerate(record.measures, start=1):
        label = f"m{i} {m.title[:40]!r}"
        for name in ("annual_savings", "investment"):
            ev = getattr(m, name)
            if ev and ev.unit.strip().lower() not in RUPEE_MULTIPLIERS:
                flags.append(f"extract: {label}: {name} has unknown money unit {ev.unit!r}")
        if m.in_summary_table and m.annual_savings is None:
            # Some summary tables give only kWh, TOE and investment (Bhimavaram table 5.1).
            flags.append(f"note: {label}: in summary table but no annual_savings")
        ranged = any(ev and ev.value_max for ev in (m.investment, m.annual_savings, m.payback))
        # The low ends of separate ranges describe different units, so they need not imply the payback.
        measure_flags = [] if ranged else check_payback(m.investment, m.annual_savings, m.payback)
        # Most manual measures print only results, so missing working is normal here.
        if m.calculation_steps:
            # Manual working is usually per fan or per lamp while the saving is a cluster total, so
            # only a per-unit saving is expected to be reached by a step.
            target = m.annual_savings if m.scope == "per_unit" else None
            measure_flags += check_working(m.parameters, m.calculation_steps, target)
        for flag in measure_flags:
            kind, message = flag.split(": ", 1)
            if message.startswith("no step reaches"):
                # Manual working often stops at fuel or kWh saved, so this is only a hint here.
                kind = "note"
            flags.append(f"{kind}: {label}: {message}")

    summary = [_rupees(m.annual_savings) for m in record.measures if m.in_summary_table]
    total = _rupees(record.total_savings)
    if total and summary and None not in summary:
        added = sum(summary)
        if abs(added - total) / total > SUM_TOLERANCE:
            flags.append(f"report: summary savings add to {added:.6g}, stated total is {total:.6g}")
    return flags
