"""Turns a HarnessResult into the paper's tables: Markdown for reading, CSV/JSON for plotting."""

import csv
import json
from dataclasses import asdict
from pathlib import Path

from evaluation.harness import HarnessResult, Table

_TITLES = {
    "task1": "Task 1: which measures?",
    "task2": "Task 2: how much? (given the DPR's own inputs)",
    "task3": "Task 3: end to end",
}


def _columns(table: Table) -> list[str]:
    return list(dict.fromkeys(metric for row in table.values() for metric in row))


def _cell(value: float | None) -> str:
    if value is None:
        return "–"
    return str(int(value)) if value.is_integer() else f"{value:.3f}"


def to_markdown(result: HarnessResult) -> str:
    lines = []
    for task, title in _TITLES.items():
        table: Table = getattr(result, task)
        lines += [f"## {title}", ""]
        if not table:
            lines += ["_No method could run yet._", ""]
            continue
        columns = _columns(table)
        lines.append("| method | " + " | ".join(columns) + " |")
        lines.append("|---" * (len(columns) + 1) + "|")
        for method, row in table.items():
            lines.append(f"| {method} | " + " | ".join(_cell(row.get(c)) for c in columns) + " |")
        lines.append("")
    lines += ["## Notes", ""] + [f"- {note}" for note in result.notes]
    return "\n".join(lines) + "\n"


def write_report(result: HarnessResult, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / "results.json", out_dir / "results.md"]
    paths[0].write_text(json.dumps(asdict(result), indent=2))
    paths[1].write_text(to_markdown(result))
    for task in _TITLES:
        table: Table = getattr(result, task)
        if not table:
            continue
        path = out_dir / f"{task}.csv"
        columns = _columns(table)
        with path.open("w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["method", *columns])
            for method, row in table.items():
                writer.writerow([method, *(row.get(c) for c in columns)])
        paths.append(path)
    return paths
