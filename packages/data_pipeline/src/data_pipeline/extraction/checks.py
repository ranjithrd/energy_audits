"""Automatic checks. `extract:` flags suggest the extraction may be wrong; `report:` flags mean the
extraction looks faithful but the report's own numbers do not add up. Calculator tests need that
distinction, because a DPR figure that cannot be reproduced is not a calculator bug."""

import re

from shared import safe_eval

from data_pipeline.extraction.schema import (
    ASSUMPTION_FIELDS,
    MONEY_FIELDS,
    NUMERIC_FIELDS,
    RUPEE_MULTIPLIERS,
    CalcStep,
    Conflict,
    Evidence,
    ExtractedDPR,
    Parameter,
)

RANGES = {
    "payback_years": (0, 30),
    "irr_pct": (-50, 500),
    "roi_pct": (-50, 500),
    "dscr": (0, 20),
    "co2_tonnes_per_year": (0, 100_000),
}
PAYBACK_TOLERANCE = 0.10
PAYBACK_ROUNDING_YEARS = 0.1
STEP_TOLERANCE = 0.02
SUM_TOLERANCE = 0.01
AGREEMENT_TOLERANCE = 0.02
IRR_TOLERANCE_POINTS = 1.0
NPV_TOLERANCE = 0.02
DSCR_TOLERANCE = 0.02
DSCR_RELATIVE_TOLERANCE = 0.03
# Indian grid factors in this period were roughly 0.7-1.0; wider so only slips get flagged.
GRID_KG_PER_KWH = (0.5, 1.3)


def _number_in_text(value: float, text: str) -> bool:
    cleaned = text.replace(",", "")
    # The lookbehind stops "Rs.4.8" being read as .4 and .8.
    found = [float(n) for n in re.findall(r"\d+(?:\.\d+)?|(?<![A-Za-z\d])\.\d+", cleaned)]
    return any(abs(n - abs(value)) <= 1e-9 for n in found)


def npv(rate: float, cash_flows: list[float]) -> float:
    return sum(flow / (1 + rate) ** year for year, flow in enumerate(cash_flows))


def irr(cash_flows: list[float]) -> float | None:
    low, high = -0.9, 10.0
    if npv(low, cash_flows) * npv(high, cash_flows) > 0:
        return None
    for _ in range(200):
        middle = (low + high) / 2
        if npv(low, cash_flows) * npv(middle, cash_flows) <= 0:
            high = middle
        else:
            low = middle
    return (low + high) / 2


def _evidence_items(record: ExtractedDPR) -> list[tuple[str, Evidence]]:
    items = [(name, getattr(record, name)) for name in NUMERIC_FIELDS if getattr(record, name)]
    if record.annual_energy_savings:
        items.append(("annual_energy_savings", record.annual_energy_savings))
    items += [(f"parameter:{p.name}", p) for p in record.parameters]
    items += [(f"cost:{c.name}", c) for c in record.cost_items]
    for name in ASSUMPTION_FIELDS:
        ev = getattr(record.assumptions, name)
        if ev:
            items.append((f"assumption:{name}", ev))
    return items


def relocate_citations(record: ExtractedDPR, pages: list[str]) -> None:
    relocate_evidence(_evidence_items(record), pages)


def relocate_evidence(items: list[tuple[str, Evidence]], pages: list[str]) -> None:
    """Point each citation at a page that really holds the value. Models confuse PDF pages with
    printed footers, so the cited page is only a hint; a value found nowhere keeps its citation and
    check_evidence flags it. Among several pages, the one sharing most of the quote's words wins."""
    for _, ev in items:
        if 1 <= ev.page <= len(pages) and _number_in_text(ev.value, pages[ev.page - 1]):
            continue
        candidates = [i for i, text in enumerate(pages, start=1) if _number_in_text(ev.value, text)]
        if candidates:
            words = set(re.findall(r"[a-z]{3,}", ev.quote.lower()))
            ev.page = max(
                candidates,
                key=lambda i: (
                    len(words & set(re.findall(r"[a-z]{3,}", pages[i - 1].lower()))),
                    -abs(i - ev.page),
                ),
            )


def check_evidence(record: ExtractedDPR, pages: list[str]) -> list[str]:
    return check_evidence_items(_evidence_items(record), pages) + check_conflicts(record.conflicts, pages)


def check_evidence_items(items: list[tuple[str, Evidence]], pages: list[str]) -> list[str]:
    # Models reformat table rows when quoting, so the test is the number on the cited page, not
    # the verbatim quote. A small number can match by chance; agreement and arithmetic cover that.
    flags = []
    for name, ev in items:
        if not 1 <= ev.page <= len(pages):
            flags.append(f"extract: {name}: cited page {ev.page} does not exist")
        elif any(
            _number_in_text(ev.value, pages[i])
            for i in (ev.page - 2, ev.page - 1, ev.page)
            if 0 <= i < len(pages)
        ):
            # A table split across a page break makes an off-by-one citation harmless.
            continue
        else:
            where = "elsewhere" if any(_number_in_text(ev.value, p) for p in pages) else "nowhere"
            flags.append(f"extract: {name}: value {ev.value} not on page {ev.page} (found {where})")
    return flags


def check_conflicts(conflicts: list[Conflict], pages: list[str]) -> list[str]:
    flags = []
    for conflict in conflicts:
        for item in conflict.values:
            if item.value is None:
                continue
            page_ok = 1 <= item.page <= len(pages)
            if not page_ok or not _number_in_text(item.value, pages[item.page - 1]):
                # Contradictions are often in words ("one month"), so this is only worth a glance.
                flags.append(f"note: conflict {conflict.field}: {item.value} not on page {item.page}")
    return flags


def _rupees(ev: Evidence | None) -> float | None:
    if ev is None or ev.unit.strip().lower() not in RUPEE_MULTIPLIERS:
        return None
    return ev.rupees()


def _rounding_allowance(printed: float) -> float:
    """Half a unit in the last printed decimal: 0.18 can stand for anything from 0.175 to 0.185."""
    decimals = len(repr(printed).split(".")[1]) if "." in repr(printed) else 0
    return 0.5 * 10**-decimals


def _money_unit(unit: str) -> str:
    """'Rs. In lakhs/year' becomes 'lakhs', and 'Rs/year' becomes 'rs'."""
    words = re.findall(r"crore|lakhs?|rs|inr|rupees", unit.lower())
    return next((w for w in words if w not in ("rs", "inr", "rupees")), words[0]) if words else ""


def check_steps(record: ExtractedDPR) -> list[str]:
    # Working often ends with payback from the headline figures, named by their field names.
    headline = {name: getattr(record, name).value for name in NUMERIC_FIELDS if getattr(record, name)}
    return check_working(
        [*record.parameters, *record.cost_items],
        record.calculation_steps,
        record.annual_savings,
        headline,
    )


def check_working(
    parameters: list[Parameter],
    steps: list[CalcStep],
    annual_savings: Evidence | None,
    known: dict[str, float] | None = None,
) -> list[str]:
    flags = []
    names = {**(known or {}), **{p.name: p.value for p in parameters}}
    for step in steps:
        try:
            result = safe_eval(step.expression, names)
        except (ValueError, KeyError, SyntaxError, ZeroDivisionError, OverflowError) as exc:
            flags.append(f"extract: step {step.output}: could not evaluate ({exc!r})")
            continue
        printed = step.stated_result
        if printed:
            allowed = max(STEP_TOLERANCE * abs(printed), _rounding_allowance(printed))
            if abs(result - printed) > allowed:
                flags.append(
                    f"report: step {step.output}: working gives {result:.6g}, report prints {printed}"
                )
        # Later steps build on what the report printed, so one slip is not reported repeatedly.
        names[step.output] = printed if printed is not None else result
    if not steps:
        flags.append("extract: no calculation steps extracted")
    elif annual_savings and _rupees(annual_savings):
        # Reports continue past the saving into payback, so any step may be the one that reaches it.
        savings = _rupees(annual_savings)
        reached = [
            step.stated_result * RUPEE_MULTIPLIERS.get(_money_unit(step.unit), 1.0)
            for step in steps
            if step.stated_result is not None
        ]
        if not any(abs(value - savings) / savings <= STEP_TOLERANCE for value in reached):
            flags.append(
                f"extract: no step reaches annual_savings {annual_savings.value} {annual_savings.unit}"
            )
    return flags


def check_payback(
    investment: Evidence | None, savings: Evidence | None, payback: Evidence | None
) -> list[str]:
    investment_rs, savings_rs = _rupees(investment), _rupees(savings)
    if not (investment_rs and savings_rs and payback and payback.value):
        return []
    implied = investment_rs / savings_rs
    # Short paybacks are printed to one decimal, so a relative test alone over-flags them.
    allowed = max(PAYBACK_TOLERANCE * payback.years(), PAYBACK_ROUNDING_YEARS)
    if abs(implied - payback.years()) > allowed:
        return [f"report: payback stated {payback.years():.2f}y, investment/savings gives {implied:.2f}y"]
    return []


def check_cost_items(record: ExtractedDPR) -> list[str]:
    investment = _rupees(record.investment)
    # Models copy "Total" and subtotal rows as items. Matching a total by value instead of by name
    # wrongly dropped the main equipment line when it alone was within 1% of the investment.
    items = [i for i in record.cost_items if "total" not in i.name.lower()]
    item_rupees = [_rupees(i) for i in items]
    if not (investment and items) or None in item_rupees:
        return []
    allowed = max(
        SUM_TOLERANCE * investment,
        _rounding_allowance(record.investment.value) * investment / record.investment.value,
    )
    # Many reports print the cost table twice (section 4 and an annexure), so any one page's
    # table may be the one that adds up.
    by_page: dict[int, float] = {}
    for item, rupees in zip(items, item_rupees, strict=True):
        by_page[item.page] = by_page.get(item.page, 0.0) + rupees
    candidates = [sum(item_rupees), *by_page.values()]
    if all(abs(total - investment) > allowed for total in candidates):
        closest = min(candidates, key=lambda total: abs(total - investment))
        return [f"report: cost items sum to {closest:.6g}, investment is {investment:.6g}"]
    return []


def check_headline(record: ExtractedDPR) -> list[str]:
    flags = []
    for name in MONEY_FIELDS:
        ev = getattr(record, name)
        if ev and ev.unit.strip().lower() not in RUPEE_MULTIPLIERS:
            flags.append(f"extract: {name}: unknown money unit {ev.unit!r}")
    for name in ("investment", "annual_savings", "payback_years"):
        if getattr(record, name) is None:
            flags.append(f"extract: {name}: missing")
    for name, (low, high) in RANGES.items():
        ev = getattr(record, name)
        if ev and not low <= (ev.years() if name == "payback_years" else ev.value) <= high:
            flags.append(f"extract: {name}: {ev.value} {ev.unit} outside plausible range")

    flags += check_payback(record.investment, record.annual_savings, record.payback_years)

    flags += check_cost_items(record)

    debt, equity = record.assumptions.debt_pct, record.assumptions.equity_pct
    if debt and equity and abs(debt.value + equity.value - 100) > 0.5:
        flags.append(f"report: debt {debt.value}% + equity {equity.value}% is not 100%")

    energy, co2 = record.annual_energy_savings, record.co2_tonnes_per_year
    electric = (record.energy_source or "").lower() == "electricity"
    yearly_kwh = energy and re.fullmatch(r"kwh\s*/\s*(yr|year|annum)", energy.unit.strip().lower())
    if energy and not re.search(r"yr|year|annum", energy.unit.lower()):
        flags.append(f"extract: annual_energy_savings has non-yearly unit {energy.unit!r}")
    if electric and yearly_kwh and co2 and energy.value:
        factor = co2.value * 1000 / energy.value
        if not GRID_KG_PER_KWH[0] <= factor <= GRID_KG_PER_KWH[1]:
            flags.append(f"report: CO2 implies {factor:.2f} kg/kWh, outside the plausible grid range")
    return flags


def check_financials(record: ExtractedDPR) -> list[str]:
    flags = []
    flows = [row.net_cash_inflow for row in record.yearly]
    investment = _rupees(record.investment)
    if not record.yearly:
        flags.append("extract: no yearly financial rows extracted")
    elif None in flows or investment is None:
        flags.append("extract: yearly net cash inflow incomplete")
    else:
        scale = 1e5 if max(abs(f) for f in flows) < investment / 1000 else 1.0
        cash_flows = [-investment, *[f * scale for f in flows]]
        # Some reports credit a salvage value in the final year, and models may or may not fold it
        # into that year's inflow, so a figure explained by either reading is not a report error.
        with_salvage = [*cash_flows[:-1], cash_flows[-1] + (record.salvage_value or 0) * scale]
        readings = [cash_flows, with_salvage]
        rate = record.assumptions.discount_rate_pct or record.assumptions.interest_pct
        if rate and record.npv:
            computed = min(
                (npv(rate.value / 100, c) for c in readings),
                key=lambda v: abs(v - (_rupees(record.npv) or 0)),
            )
            stated = _rupees(record.npv)
            # Lakh figures print to two decimals, so rounding alone can move a small NPV noticeably.
            rounding = (len(flows) + 1) * _rounding_allowance(0.01) * scale
            if stated and abs(computed - stated) > max(NPV_TOLERANCE * abs(stated), rounding):
                flags.append(
                    f"report: NPV from printed cash flows is {computed:.6g}, report states {stated:.6g}"
                )
        computed_irr = irr(cash_flows)
        if record.irr_pct:
            options = [v for v in map(irr, readings) if v is not None]
            computed_irr = min(options, key=lambda v: abs(v * 100 - record.irr_pct.value), default=None)
        if computed_irr is not None and record.irr_pct:
            if abs(computed_irr * 100 - record.irr_pct.value) > IRR_TOLERANCE_POINTS:
                flags.append(
                    f"report: IRR from cash flows is {computed_irr * 100:.1f}%, "
                    f"report states {record.irr_pct.value}%"
                )

    # DPRs compute "average DSCR" several ways: the mean of yearly ratios, or a total over the loan's
    # years of either the net cash inflow or PAT + depreciation + interest, divided by total debt
    # service. Any one matching means the printed figure is explained.
    dscrs = [row.dscr for row in record.yearly if row.dscr is not None]
    candidates = [sum(dscrs) / len(dscrs)] if dscrs else []
    service = [row for row in record.yearly if (row.interest or 0) + (row.principal or 0) > 0]
    total_service = sum((row.interest or 0) + (row.principal or 0) for row in service)
    if service and all(row.net_cash_inflow is not None for row in service):
        candidates.append(sum(row.net_cash_inflow for row in service) / total_service)
    if service and all(row.pat is not None for row in service):
        earnings = sum(row.pat + (row.book_depreciation or 0) + (row.interest or 0) for row in service)
        candidates.append(earnings / total_service)
    # Yearly rows are printed rounded, which moves a recomputed total by a few percent.
    allowed = record.dscr and max(DSCR_TOLERANCE, DSCR_RELATIVE_TOLERANCE * record.dscr.value)
    if candidates and record.dscr and min(abs(c - record.dscr.value) for c in candidates) > allowed:
        shown = ", ".join(f"{c:.2f}" for c in candidates)
        flags.append(f"report: DSCR recomputes to {shown}, report states {record.dscr.value}")
    if not record.sensitivity:
        flags.append("extract: no sensitivity rows extracted")
    return flags


def _comparable(name: str, ev: Evidence) -> float:
    if name == "payback_years":
        return ev.years()
    return ev.rupees() if name in MONEY_FIELDS else ev.value


def check_agreement(first: ExtractedDPR, second: ExtractedDPR) -> list[str]:
    flags = []
    for name in NUMERIC_FIELDS:
        a, b = getattr(first, name), getattr(second, name)
        if a is None and b is not None:
            # Only this direction matters: Gemini misses far more than Haiku, as the hand checks showed.
            flags.append(f"extract: {name}: primary model missed a value the second model found")
        elif a and b:
            try:
                x, y = _comparable(name, a), _comparable(name, b)
            except KeyError:
                flags.append(f"extract: {name}: unknown unit, cannot compare")
                continue
            if abs(x - y) > AGREEMENT_TOLERANCE * max(abs(x), abs(y), 1e-9):
                flags.append(f"extract: {name}: models disagree ({a.value} {a.unit} vs {b.value} {b.unit})")
    for name in ASSUMPTION_FIELDS:
        # O&M is legitimately printed both as a percentage and as a rupee amount.
        if name == "om_cost":
            continue
        a, b = getattr(first.assumptions, name), getattr(second.assumptions, name)
        if a and b and abs(a.value - b.value) > AGREEMENT_TOLERANCE * max(abs(a.value), abs(b.value), 1e-9):
            flags.append(f"extract: assumption {name}: models disagree ({a.value} vs {b.value})")
    return flags
