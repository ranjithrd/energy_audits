"""Turns what the user gives the web app (typed text, CSV, XLSX, PDF) into a UnitBaseline, and their
replies to the agent's questions into spot readings.

The model only transcribes: every number it puts in a baseline or a reading must appear in what the
user gave, and any that don't are listed back to the user rather than used silently.
"""

import csv
import io
import json
import re

from contracts import SpotReading, UnitBaseline
from pydantic import BaseModel, ValidationError
from shared import LLMClient

MAX_SOURCE_CHARS = 30_000
NUMBER = re.compile(r"-?\d[\d,]*\.?\d*")

BASELINE_SYSTEM = """You turn what a factory or campus owner tells you into an energy-audit baseline.
Return only JSON matching this schema:
{schema}
Rules:
- Copy numbers exactly as the user wrote them (you may drop thousands separators). Never estimate,
  convert or fill in a number the user did not give; leave the field null instead.
- One equipment entry per distinct machine or group; use quantity for identical units.
- Monthly bills go in energy_bills; a per-kWh rate or contract demand goes in tariffs.
- Measurements and figures that fit no other field (motor load %, flue gas temperature, fuel price)
  go in spot_readings with their unit.
- sector is a short lowercase phrase (e.g. "edible oil", "textile dyeing", "college campus");
  cluster is the town or industrial cluster if given, else "".
- If a current baseline is given, update it with the new information and keep everything else."""

ANSWER_SYSTEM = """The auditor asked a plant owner some questions; turn the owner's reply into readings.
Return only JSON: {"readings": [{"parameter": str, "value": number, "unit": str,
"equipment_name": str | null}]}.
Copy each number exactly as written. Skip anything the owner did not give a number for. Use the
question's wording for parameter, and the unit the owner used (h/yr, %, kW, Rs/kWh, kg/h ...)."""


class Draft(BaseModel):
    """A baseline read from the user's inputs, with what it still lacks."""

    unit: UnitBaseline
    critical: list[str]
    helpful: list[str]
    unverified: list[str]  # numbers the model wrote that the user's text doesn't contain


def read_file(filename: str, content: bytes) -> str:
    """The file as text the model can read; raises ValueError for a format we can't read."""
    name = filename.lower()
    if name.endswith((".csv", ".txt", ".json")):
        return content.decode("utf-8", errors="ignore")
    if name.endswith((".xlsx", ".xlsm")):
        import openpyxl

        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        out = io.StringIO()
        for sheet in book.worksheets:
            out.write(f"# Sheet: {sheet.title}\n")
            writer = csv.writer(out)
            for row in sheet.iter_rows(values_only=True):
                if any(v is not None for v in row):
                    writer.writerow(["" if v is None else v for v in row])
        return out.getvalue()
    if name.endswith(".pdf"):
        import pypdf

        reader = pypdf.PdfReader(io.BytesIO(content))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        if not text.strip():
            raise ValueError("this PDF has no text layer (a scan); type the figures or attach a spreadsheet")
        return text
    raise ValueError("only CSV, XLSX, PDF, TXT and JSON files can be read")


def extract_baseline(
    llm: LLMClient, sources: list[str], name: str, current: UnitBaseline | None = None
) -> Draft:
    source = "\n\n---\n\n".join(sources)[:MAX_SOURCE_CHARS]
    prompt = f"Plant name: {name}\n\nWhat the owner gave:\n{source}"
    if current is not None:
        prompt += f"\n\nCurrent baseline to update:\n{current.model_dump_json()}"
    system = BASELINE_SYSTEM.format(schema=json.dumps(UnitBaseline.model_json_schema()))
    data = _json(llm.complete(prompt, system=system, json_mode=True))
    data.setdefault("unit_name", name)
    data.setdefault("sector", "")
    data.setdefault("cluster", "")
    try:
        unit = UnitBaseline.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"couldn't read a baseline from that: {exc.errors()[0]['msg']}") from exc
    known = _numbers(source) | (_numbers(current.model_dump_json()) if current else set())
    critical, helpful = gaps(unit)
    return Draft(unit=unit, critical=critical, helpful=helpful, unverified=_unverified(unit, known))


def read_answers(llm: LLMClient, questions: list[str], reply: str) -> list[SpotReading]:
    prompt = "Questions:\n" + "\n".join(f"- {q}" for q in questions) + f"\n\nOwner's reply:\n{reply}"
    data = _json(llm.complete(prompt, system=ANSWER_SYSTEM, json_mode=True))
    known = _numbers(reply)
    readings = []
    for item in data.get("readings", []):
        try:
            reading = SpotReading.model_validate(item)
        except ValidationError:
            continue
        # A reading whose number isn't in the reply was made up or converted; the agent must not use it.
        if _canonical(reading.value) in known:
            readings.append(reading)
    return readings


def gaps(unit: UnitBaseline) -> tuple[list[str], list[str]]:
    """What the baseline lacks. Critical: no measure can be costed without it. Helpful: sharpens a
    figure. Ordered so the gap that blocks the most energy comes first."""
    critical, helpful = [], []
    if not any(t.energy_rate_per_kwh for t in unit.tariffs) and not any(
        b.electricity_cost and b.electricity_kwh for b in unit.energy_bills
    ):
        critical.append("Electricity price (₹/kWh), or a month's bill with units and amount")
    big_first = sorted(unit.equipment, key=lambda e: -(e.nameplate_kw or 0) * e.quantity)
    for e in big_first:
        if e.operating_hours_per_year is None and unit.operating_hours_per_year is None:
            critical.append(f"Operating hours per year of {e.name}")
        if e.nameplate_kw is None and e.nameplate_capacity is None:
            critical.append(f"Rating of {e.name} (kW, or capacity with its unit)")
    if not unit.equipment:
        critical.append("The main energy-using equipment (boilers, furnaces, motors, compressors, pumps)")
    if not unit.energy_bills:
        helpful.append("Monthly energy bills for the last year (electricity and fuel)")
    if not unit.spot_readings:
        helpful.append("Measured loads or temperatures (motor load %, flue gas temperature)")
    return critical, helpful


# How each baseline field reads to a plant owner, with the unit to show after the value.
FIELD_WORDS = {
    "quantity": ("how many", ""),
    "nameplate_kw": ("rating", "kW"),
    "nameplate_capacity": ("capacity", ""),
    "age_years": ("age", "years"),
    "operating_hours_per_year": ("running hours", "h/yr"),
    "energy_rate_per_kwh": ("electricity price", "₹/kWh"),
    "demand_rate_per_kva": ("demand charge", "₹/kVA"),
    "sanctioned_demand_kva": ("sanctioned demand", "kVA"),
    "contract_demand_kva": ("contract demand", "kVA"),
    "electricity_kwh": ("electricity used", "kWh"),
    "electricity_cost": ("electricity bill", "₹"),
    "value": ("", ""),
}
SECTION_WORDS = {"tariffs": "Electricity tariff", "energy_bills": "Bill", "spot_readings": "Reading"}


def _unverified(unit: UnitBaseline, known: set[str]) -> list[str]:
    """Numbers the model wrote that the owner's text doesn't contain, described as the owner would say
    them ("Mustard oil expeller: how many = 2"), never as field paths."""
    data = unit.model_dump()
    found = []
    for path, value in _number_fields(data):
        if _canonical(value) not in known:
            found.append(_describe(path, value, data))
    return found


def _describe(path: str, value: float, data: dict) -> str:
    section, index, field = re.match(r"(\w+)(?:\[(\d+)\])?(?:\.(\w+))?", path).groups()
    item = data[section][int(index)] if index is not None else None
    if section == "equipment":
        thing = item["name"]
    elif section == "spot_readings":
        thing = item["parameter"]
    elif section == "energy_bills":
        thing = f"Bill for {item['month']}"
    else:
        thing = SECTION_WORDS.get(section, "Plant")
    words, unit = FIELD_WORDS.get(field or section, ((field or section).replace("_", " "), ""))
    if section == "spot_readings":
        unit = item.get("unit", "")
    shown = f"{value:,.4g} {unit}".strip()
    return f"{thing}: {words} {shown}".replace(":  ", ": ") if words else f"{thing}: {shown}"


def _number_fields(data, path: str = ""):
    if isinstance(data, dict):
        for k, v in data.items():
            if k == "quantity" and v == 1:  # the schema default, not something the model wrote
                continue
            yield from _number_fields(v, f"{path}.{k}" if path else k)
    elif isinstance(data, list):
        for i, v in enumerate(data):
            yield from _number_fields(v, f"{path}[{i}]")
    elif isinstance(data, int | float) and not isinstance(data, bool):
        yield path, data


WORDS = "zero one two three four five six seven eight nine ten eleven twelve".split()
NUMBER_WORD = re.compile(r"\b(" + "|".join(WORDS) + r")\b", re.I)


def _numbers(text: str) -> set[str]:
    """Every number the text states, in digits or as a word up to twelve ("two expellers")."""
    words = {_canonical(WORDS.index(w.lower())) for w in NUMBER_WORD.findall(text)}
    return words | {
        _canonical(float(m.replace(",", "")))
        for m in NUMBER.findall(text)
        if m.replace(",", "") not in ("", "-")
    }


def _canonical(value: float) -> str:
    return f"{float(value):.6g}"


def _json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("the model returned no JSON")
    return json.loads(match.group(0))
