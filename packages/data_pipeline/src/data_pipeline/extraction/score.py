"""Score an extraction against a hand-read ground truth, listing every miss."""

import argparse
import json
import re
from pathlib import Path

from data_pipeline.extraction.checks import _comparable, _rupees
from data_pipeline.extraction.manual_schema import ManualExtraction
from data_pipeline.extraction.schema import ExtractedDPR


def _close(a: float | None, b: float | None) -> bool:
    # A null in the truth file means the report has no such value, so the record must have none too.
    if b is None:
        return a is None
    return a is not None and b is not None and abs(a - b) <= max(abs(b) * 0.001, 1e-6)


def score(record: ExtractedDPR, truth: dict) -> dict[str, list[str]]:
    misses: dict[str, list[str]] = {}

    def tally(group: str, label: str, ok: bool) -> None:
        misses.setdefault(group, [])
        misses.setdefault(f"{group}__total", []).append(label)
        if not ok:
            misses[group].append(label)

    for name, want in truth["headline"].items():
        ev = getattr(record, name)
        tally("headline", name, ev is not None and _close(_comparable(name, ev), want))
    for name, want in truth["assumptions"].items():
        ev = getattr(record.assumptions, name)
        options = want if isinstance(want, list) else [want]
        tally("assumptions", name, ev is not None and any(_close(ev.value, o) for o in options))
    available = [p.value for p in record.parameters]
    for label, want in truth["parameters"].items():
        # A list means equivalent forms the report prints, such as 900 W and 0.9 kW.
        options = want if isinstance(want, list) else [want]
        tally("parameters", label, any(_close(have, o) for have in available for o in options))
    costs = [c.value for c in record.cost_items]
    for label, want in truth["cost_items"].items():
        tally("cost_items", label, any(_close(have, want) for have in costs))
    rows = {row.year: row for row in record.yearly}
    for year, wanted in truth["yearly"].items():
        for name, want in wanted.items():
            row = rows.get(int(year))
            tally("yearly", f"y{year}.{name}", row is not None and _close(getattr(row, name), want))
    for scenario, wanted in truth["sensitivity"].items():
        for name, want in wanted.items():
            row = next((r for r in record.sensitivity if scenario in r.scenario.lower()), None)
            tally("sensitivity", f"{scenario}.{name}", row is not None and _close(getattr(row, name), want))
    for label, values in truth["conflicts"].items():
        found = any(
            all(any(_close(item.value, want) for item in conflict.values) for want in values)
            for conflict in record.conflicts
        )
        tally("conflicts", label, found)
    return misses


def _any_close(have: float | None, want: object) -> bool:
    # A list means accepted alternatives, such as a chapter figure and its summary-table row.
    return any(_close(have, option) for option in (want if isinstance(want, list) else [want]))


def score_manual(record: ManualExtraction, truth: dict) -> dict[str, list[str]]:
    misses: dict[str, list[str]] = {"measures": [], "measures__total": []}
    for name in ("total_savings", "total_investment"):
        misses["measures__total"].append(name)
        ev = getattr(record, name)
        if not _any_close(ev.value if ev else None, truth[name]):
            misses["measures"].append(name)
    for wanted in truth["measures"]:
        # Measures are matched by title, since manuals name them differently in each chapter.
        match = next((m for m in record.measures if re.search(wanted["key"], m.title.lower())), None)
        for name in ("annual_savings", "investment", "payback", "in_summary_table"):
            label = f"{wanted['key']}.{name}"
            misses["measures__total"].append(label)
            if match is None:
                ok = False
            elif name == "in_summary_table":
                ok = match.in_summary_table == wanted[name]
            else:
                ev = getattr(match, name)
                # Truth money is in lakh; a manual may print a small cost in rupees instead.
                value = (
                    _rupees(ev) / 1e5 if name != "payback" and _rupees(ev) is not None else ev and ev.value
                )
                ok = _any_close(value, wanted[name])
            if not ok:
                misses["measures"].append(label)
    misses["conflicts"], misses["conflicts__total"] = [], []
    for label, values in truth["conflicts"].items():
        misses["conflicts__total"].append(label)
        if not any(
            all(any(_close(item.value, want) for item in conflict.values) for want in values)
            for conflict in record.conflicts
        ):
            misses["conflicts"].append(label)
    return misses


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, required=True)
    parser.add_argument("--extraction", type=Path, required=True)
    args = parser.parse_args()
    truth = json.loads(args.truth.read_text())
    if "measures" in truth:
        result = score_manual(ManualExtraction.model_validate_json(args.extraction.read_text()), truth)
    else:
        result = score(ExtractedDPR.model_validate_json(args.extraction.read_text()), truth)
    right = total = 0
    for group in [k for k in result if not k.endswith("__total")]:
        count = len(result[f"{group}__total"])
        total += count
        right += count - len(result[group])
        print(f"{group:12} {count - len(result[group]):3}/{count:<3} missed: {result[group]}")
    print(f"{'TOTAL':12} {right:3}/{total:<3}")


if __name__ == "__main__":
    main()
