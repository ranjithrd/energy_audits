"""The audit as a printable report: one HTML template, served as a page or rendered to PDF.

WeasyPrint needs pango from Homebrew on macOS; cli.py points the dynamic loader at it.
"""

import re
import time
from datetime import datetime
from pathlib import Path

import calculators
from contracts import AuditReport, UnitBaseline
from jinja2 import Environment, FileSystemLoader, select_autoescape

from agent.totals import money, totals, years

TEMPLATES = Path(__file__).parent / "templates"
FONT_DIRS = [Path.home() / "Library" / "Fonts", Path("/Library/Fonts")]

CONFIDENCE = {
    "calculated": ("Calculated", "Worked out from the plant's own data."),
    "estimated": ("Estimated", "Uses some figures from similar plants; confirm them on site."),
    "indicative": ("Needs data", "Worth doing, but the plant's data is not enough to cost it yet."),
}
SOURCE = {
    "unit": "Plant data",
    "run": "Calculated",
    "derived": "Calculated",
    "case": "Similar plant",
    "constant": "Standard value",
}
UNIT_SUFFIX = re.compile(r"_(pct|kw|kwh|kcal|c|kg|hp|tph|lpd|per_kwh|per_hr|per_year)$")


ACRONYMS = {"npv": "NPV", "irr": "IRR", "co2": "CO₂", "kwh": "kWh"}
STREAM_UNIT = re.compile(r"\b(s\d) unit\b")


def _humanize(name: str) -> str:
    words = UNIT_SUFFIX.sub("", name).split("_")
    text = " ".join(ACRONYMS.get(w, w) for w in words)
    return text[:1].upper() + text[1:]


def _number(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.4g}"


def _unit_label(unit: str | None) -> str:
    if not unit:
        return ""
    return unit.replace("currency", "₹").replace("_per_", "/").replace("hours", "h").replace("_", " ")


def _value(v, unit: str, inputs: dict) -> str:
    """An input with its unit. Multi-stream calculators name units "s1 unit"; the stream's own unit
    (kg, kWh) is another input, so it is substituted in."""
    if not isinstance(v, int | float):
        return str(v)
    unit = STREAM_UNIT.sub(lambda m: str(inputs.get(f"{m[1]}_unit") or "unit"), unit).replace("/year", "/yr")
    if unit == "₹":
        return money(v)
    if unit.startswith("₹/"):
        return (money(v) if abs(v) >= 1000 else f"₹{v:,.2f}") + unit[1:]
    return f"{_number(v)}%" if unit == "%" else f"{_number(v)} {unit}".strip()


def _output(name: str, v: float) -> str:
    if name == "payback_years":
        return years(v)
    if name == "irr":
        return f"{v * 100:.1f}%"
    if name == "npv":
        return money(v)
    if "co2" in name:
        return f"{v:,.1f} t CO₂/yr"
    if name.endswith("_kwh"):
        return f"{v:,.0f} kWh/yr"
    if "cost" in name or name == "annual_savings":
        return f"{money(v)}/yr"
    return _number(v) + (" per year" if name.startswith("annual") else "")


def _precedents(m) -> str | None:
    r = m.precedent_range
    if r is None:
        return None

    def span(lo, hi, f):
        if lo is None and hi is None:
            return None
        return (
            f(lo if lo is not None else hi)
            if lo is None or hi is None or f(lo) == f(hi)
            else f"{f(lo)}–{f(hi)}"
        )

    saved = span(r.annual_savings_min, r.annual_savings_max, money)
    paid = span(r.payback_years_min, r.payback_years_max, years)
    parts = [p for p in (saved and f"saved {saved} a year", paid and f"paid back in {paid}") if p]
    return (
        f"Similar projects {' and '.join(parts)} ({r.cases} case{'s' if r.cases > 1 else ''})."
        if parts
        else None
    )


CASE_IDS = re.compile(r"\s*\[([^\]]+)\]\s*$")


def _note(note: str) -> str:
    """A note without its trailing case ids, which mean nothing to the owner; the count stays."""
    note = note.replace("Reviewer flagged (the agent then revised): ", "Corrected after review: ")
    match = CASE_IDS.search(note)
    if not match:
        return note
    n = len(match[1].split(","))
    return f"{note[: match.start()]} (based on {n} similar project{'s' if n > 1 else ''})"


def _font_faces() -> str:
    faces = []
    for weight, style in ((400, "Regular"), (600, "SemiBold"), (700, "Bold")):
        path = next(
            (d / f"Nacelle-{style}.otf" for d in FONT_DIRS if (d / f"Nacelle-{style}.otf").exists()), None
        )
        if path:
            faces.append(
                f'@font-face {{ font-family: Nacelle; font-weight: {weight}; src: url("{path.as_uri()}"); }}'
            )
    return "\n".join(faces)


_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape())
_env.filters.update(money=money, years=years, humanize=_humanize, output=_output, note=_note)


def render_html(name: str, unit: UnitBaseline | None, report: AuditReport, answers: list[str]) -> str:
    units = {s.name: {f.name: _unit_label(f.unit) for f in s.input_fields} for s in calculators.list_specs()}
    t = totals(report.measures)
    order = {title: i for i, title in enumerate(t.counted + t.alternatives + t.need_data)}
    measures = sorted(report.measures, key=lambda m: order.get(m.title, len(order)))
    return _env.get_template("report.html").render(
        name=name,
        unit=unit,
        report=report,
        measures=measures,
        totals=t,
        answers=answers,
        units=units,
        value=_value,
        source=lambda s: SOURCE.get((s or "").split(":")[0], s or ""),
        precedents=_precedents,
        confidence=CONFIDENCE,
        date=datetime.fromtimestamp(time.time()).strftime("%d %B %Y"),
        font_faces=_font_faces(),
    )


def render_pdf(html: str) -> bytes:
    import weasyprint  # imported here so the API starts even where pango is missing

    return weasyprint.HTML(string=html, base_url=str(TEMPLATES)).write_pdf()
