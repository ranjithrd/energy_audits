"""Audit totals and the number formats the report uses; the web app's totals.ts and format.ts mirror
these rules for the live panel."""

from contracts import Measure
from pydantic import BaseModel


class Totals(BaseModel):
    savings: float
    investment: float
    payback_years: float | None
    co2: float
    counted: list[str]
    alternatives: list[str]
    need_data: list[str]
    priced: int


def totals(measures: list[Measure]) -> Totals:
    """Adds calculated and estimated measures. Two costed measures on the same equipment would
    double-count, so for each equipment (or measure family, when the agent didn't name the equipment)
    only the larger saving counts and the rest are alternatives."""
    quantified = [m for m in measures if m.confidence in ("calculated", "estimated")]
    best: dict[str, Measure] = {}
    for m in quantified:
        key = m.equipment or m.technology
        if key not in best or (m.annual_savings_value or 0) > (best[key].annual_savings_value or 0):
            best[key] = m
    counted = list(best.values())
    financed = [m for m in counted if m.investment and m.annual_savings_value]
    financed_savings = sum(m.annual_savings_value for m in financed)
    investment = sum(m.investment for m in financed)
    return Totals(
        savings=sum(m.annual_savings_value or 0 for m in counted),
        investment=investment,
        payback_years=investment / financed_savings if financed_savings > 0 else None,
        co2=sum(m.co2_savings_tonnes_per_year or 0 for m in counted),
        counted=[m.title for m in counted],
        alternatives=[m.title for m in quantified if m not in counted],
        need_data=[m.title for m in measures if m.confidence == "indicative"],
        priced=len(financed),
    )


def money(v: float | None) -> str:
    if v is None:
        return "—"
    sign, a = ("−" if v < 0 else ""), abs(v)
    if a >= 1e7:
        return f"{sign}₹{a / 1e7:,.2f} crore"
    if a >= 1e5:
        return f"{sign}₹{a / 1e5:,.2f} lakh"
    return f"{sign}₹{_indian(a)}"


def _indian(a: float) -> str:
    """12,34,567 grouping, as Indian reports write rupees."""
    whole = f"{a:.0f}"
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + groups + [tail])


def years(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{round(v * 12)} months" if v < 1 else f"{v:.1f} years"
