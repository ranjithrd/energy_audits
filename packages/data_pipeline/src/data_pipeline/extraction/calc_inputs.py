"""Arranges each DPR's own cited figures as its calculator's inputs, so evaluation (Task 2) can run the
calculator on the DPR and compare savings.

DPRs name their inputs freely ("power_saving", "net_power_saving", "power_savings_kw"), so a model reads
the DPR's inputs and writes, for each calculator input, a formula over the DPR's input names. The model
does no arithmetic: code evaluates the formulas, and a formula may contain no number except a unit
conversion. Inputs that already state the savings are withheld, or the calculator would just echo the
DPR's answer. The model's mappings are cached per DPR; resolving them into numbers costs nothing.
"""

import argparse
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import calculators
from contracts import DPRRecord
from dotenv import load_dotenv
from pydantic import BaseModel
from shared import ApiLLMClient, get_logger, read_jsonl, safe_eval, unknown_literals

from data_pipeline.extraction.extract import parse_model
from data_pipeline.extraction.run import PRIMARY_MODEL, BudgetExceeded, _add_spend, _load_spend

logger = get_logger(__name__)

# A DPR input whose name says it is the result (a saving, a payback) cannot feed the calculator that is
# meant to reproduce that result. The exceptions are calculators whose method *is* a cited saving rate.
RESULT_NAME = re.compile(r"sav|payback|benefit|reduction_in")
SAVING_RATE_INPUTS = {"saving_pct", "vfd_savings_fraction"}
TEXT_UNITS = {None, "text"}

PROMPT = """You arrange a BEE detailed project report's own figures as the inputs of an energy-savings
calculator. You never do arithmetic yourself: for each calculator input write a formula over the DPR
input names listed (Python syntax, + - * / and parentheses). Bare numbers are allowed only as unit
conversions: 100 (percent, or lakh is 100000), 1000, 100000, 860 (kcal per kWh), 0.746 (kW per hp),
24, 365, 12, 60, 3600, 4.1868. A ratio such as 0.8 becomes a percentage as name * 100. Hours per year
are hours_per_day * days. Text inputs (a fuel name, a unit name, a basis) take a short literal text.

Do not use inputs that state the measure's result (power saving, energy saving, money saving, payback):
the point is to recompute that result. If the calculator's method does not match how the DPR works out
its saving, pick another calculator from the list whose method does match. If none does, answer fits=false
with the reason and an exclusion: "out_of_scope" if the saving is not an energy saving (production cost,
labour, scrap, yield), "incomplete" if the DPR lacks a figure every suitable method needs (no tariff, no
operating hours), or "no_calculator" if it is an energy saving no listed calculator can model.

Answer JSON only:
{"fits": true|false, "calculator": "<name>", "exclusion": null|"out_of_scope"|"incomplete"|"no_calculator",
 "reason": "...", "inputs": {"<calculator input>": "<formula or text>"}}"""
# Finance, CO2 and bill checks are not savings methods a DPR measure could be reproduced with.
NOT_SAVINGS = {"finance_metrics", "co2_savings", "bill_based_checks"}


class CalcMapping(BaseModel):
    fits: bool
    calculator: str | None = None
    # Why nothing fits, when nothing does: the saving is not energy (out_of_scope), the DPR lacks a figure any
    # method needs (incomplete), or it is an energy method no calculator models yet (no_calculator).
    exclusion: Literal["out_of_scope", "incomplete", "no_calculator"] | None = None
    reason: str = ""
    inputs: dict[str, str | float] = {}


def identifier(name: str) -> str:
    return re.sub(r"\W+", "_", name.strip().lower()).strip("_")


def dpr_values(record: DPRRecord) -> dict[str, float]:
    return {identifier(i.name): i.value for i in record.inputs if i.role != "financial"}


def _spec(name: str):
    return next((s for s in calculators.list_specs() if s.name == name), None)


def _describe(spec) -> dict:
    return {
        "name": spec.name,
        "description": spec.description,
        "inputs": [
            {"name": f.name, "unit": f.unit, "required": f.required, "description": f.description}
            for f in spec.input_fields
        ],
    }


def _request(record: DPRRecord) -> str:
    inputs = [
        {"name": identifier(i.name), "value": i.value, "unit": i.unit, "role": i.role}
        for i in record.inputs
        if i.role != "financial"
    ]
    steps = [f"{s.output} = {s.expression}" for s in record.calculation_steps]
    return json.dumps(
        {
            "measure": record.measure_title,
            "assigned_calculator": _describe(_spec(record.calculator_name)),
            "other_calculators": [
                _describe(s)
                for s in calculators.list_specs()
                if s.name not in NOT_SAVINGS and s.name != record.calculator_name
            ],
            "dpr_inputs": inputs,
            "dpr_working": steps,
        },
        indent=1,
    )


def resolve(record: DPRRecord, mapping: CalcMapping) -> tuple[str | None, dict[str, float | str], str | None]:
    """Evaluates a cached mapping into (calculator, inputs), or explains why it cannot be used."""
    if not mapping.fits:
        return None, {}, f"{mapping.exclusion or 'no_calculator'}: {mapping.reason or 'no reason given'}"
    name_ = mapping.calculator or record.calculator_name
    spec = _spec(name_)
    if spec is None or spec.name in NOT_SAVINGS:
        return None, {}, f"unknown savings calculator {name_!r}"
    units = {f.name: f.unit for f in spec.input_fields}
    values = dpr_values(record)
    inputs: dict[str, float | str] = {}
    for name, formula in mapping.inputs.items():
        if name not in units:
            continue
        if units[name] in TEXT_UNITS and not isinstance(formula, int | float):
            inputs[name] = str(formula)
            continue
        expression = str(formula)
        used = set(re.findall(r"[A-Za-z_]\w*", expression))
        if name not in SAVING_RATE_INPUTS and (circular := sorted(u for u in used if RESULT_NAME.search(u))):
            return None, {}, f"{name} uses the DPR's result {circular}"
        try:
            if stray := unknown_literals(expression):
                return None, {}, f"{name} = {expression} has numbers {stray} that are not unit conversions"
            inputs[name] = safe_eval(expression, values)
        except KeyError as exc:
            return None, {}, f"{name} = {expression} names {exc}, which is not a DPR input"
        except (ValueError, SyntaxError, ZeroDivisionError) as exc:
            return None, {}, f"{name} = {expression} cannot be evaluated: {exc}"
    return spec.name, inputs, None


def map_record(client, record: DPRRecord, cache: Path, spend_path: Path, budget: float) -> CalcMapping:
    if cache.exists():
        return CalcMapping.model_validate_json(cache.read_text())
    spent = _load_spend(spend_path)
    if spent >= budget:
        raise BudgetExceeded(f"spent ${spent:.4f} of ${budget:.2f}")
    before = client.total_cost_usd
    try:
        reply = client.complete(_request(record), system=PROMPT, json_mode=True)
    finally:
        _add_spend(spend_path, client.total_cost_usd - before)
    mapping = parse_model(reply, CalcMapping)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(mapping.model_dump_json(indent=1))
    return mapping


def cache_dir(extraction_root: Path) -> Path:
    # A prompt change must not reuse mappings made under the old prompt.
    return extraction_root / "calc_inputs" / hashlib.sha256(PROMPT.encode()).hexdigest()[:8]


def attach(records: list[DPRRecord], extraction_root: Path) -> None:
    """Fills calculator_inputs on every record whose mapping is cached. Free."""
    directory = cache_dir(extraction_root)
    for record in records:
        cache = directory / f"{record.dpr_id}.json"
        if not cache.exists():
            continue
        mapping = CalcMapping.model_validate_json(cache.read_text())
        record.mapped_calculator, record.calculator_inputs, record.calculator_inputs_note = resolve(
            record, mapping
        )
        if record.calculator_inputs:
            record.calculator_status = "mapped"
        else:
            # A mapping that fits but cannot be evaluated (a bad formula) counts as no calculator.
            record.calculator_status = (
                (mapping.exclusion or "no_calculator") if not mapping.fits else "no_calculator"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dprs", type=Path, required=True)
    parser.add_argument("--extraction-root", type=Path, required=True)
    parser.add_argument("--budget-usd", type=float, default=6.5, help="cap on the shared spend ledger")
    parser.add_argument("--limit", type=int, help="map only the first N DPRs, for piloting")
    args = parser.parse_args()

    load_dotenv()
    key = os.environ["OPENROUTER_API_KEY"]
    spend_path = args.extraction_root / "spend.json"
    directory = cache_dir(args.extraction_root)
    # Power factor DPRs are mapped too: bill_based_checks returns no saving, so the mapper either fits their
    # before/after charges to another calculator or records why it can't.
    records = read_jsonl(args.dprs, DPRRecord)

    def one(record: DPRRecord) -> None:
        try:
            # A client per request: the spend ledger records each call's own cost, which a client shared
            # across threads cannot tell apart from the other calls in flight.
            client = ApiLLMClient(model=PRIMARY_MODEL, api_key=key)
            map_record(client, record, directory / f"{record.dpr_id}.json", spend_path, args.budget_usd)
        except ValueError as exc:
            # One unparseable reply must not stop the run; nothing is cached, so a re-run retries it.
            logger.warning("%s: %s", record.dpr_id, exc)

    # Each request is independent and the spend ledger is updated under a lock, so run several at once.
    with ThreadPoolExecutor(max_workers=8) as pool:
        try:
            list(pool.map(one, records[: args.limit]))
        except BudgetExceeded as exc:
            logger.error("stopping: %s", exc)
            raise SystemExit(1) from exc
    attach(records, args.extraction_root)
    usable = sum(bool(r.calculator_inputs) for r in records)
    print(f"{usable}/{len(records)} DPRs have calculator inputs. Ledger ${_load_spend(spend_path):.4f}.")


if __name__ == "__main__":
    main()
