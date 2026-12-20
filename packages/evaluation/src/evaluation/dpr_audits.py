"""Task 3 on real data: audit a unit built from one DPR's baseline facts, with that DPR's cluster held out,
and compare the report with what the DPR itself proposed and saved.

A typical unit assembled from a whole cluster cannot be compared with any single DPR's rupee figure; a
unit built from one DPR can. The sample is DPRs whose own figures a calculator reproduces (Task 2, within
10%), so a miss is the agent's, not an inconsistent DPR's. DPRs whose calculator takes a cited saving rate
are left out: the unit would have to hand the agent that rate.

Four modes:
- spec: every baseline fact plus the proposed equipment's specification (what a vendor quote gives), but
  no result. The agent's own method accuracy: the headline number.
- full: every baseline fact, no specification; the agent borrows it from precedents. A pre-quote estimate.
- thin: only rated sizes and prices.
- ask: thin, but a simulated auditor answers the agent's questions from the held-back facts.
spec against full is what the vendor data is worth; thin against ask is what asking is worth.
"""

import argparse
import json
import re
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median

import calculators
from contracts import AuditReport, DPRRecord, SpotReading, UnitBaseline
from data_pipeline.units import build_dpr_unit
from pydantic import BaseModel
from shared import read_jsonl

from evaluation.harness import report_inconsistent
from evaluation.metrics import relative_error, share_within
from evaluation.simulated_auditor import SimulatedAuditor, split_facts
from evaluation.unit_screen import screened_out

Answerer = Callable[[list[str]], list]
# Returns the report and what the audit cost (None when unknown, e.g. a scripted model).
Auditor = Callable[[UnitBaseline, str, Answerer | None], tuple[AuditReport, float | None]]
WORKERS = 16
MODES = ("spec", "full", "thin", "ask", "price_shift")
# Memorisation check: the spec unit with every price raised by this factor. Savings are linear in price, so
# an agent that calculates reports savings this much higher; one reciting a remembered DPR figure does not.
PRICE_SHIFT = 1.2
PRICE_READING = re.compile(r"rs\.?\s*/|/\s*kwh|tariff|price|cost_per|rate_rs|rs_per", re.I)
# A DPR figure that states the measure's result; never given to the agent in any mode.
RESULT_NAME = re.compile(r"sav|payback|benefit|irr|npv|reduction")
CIRCULAR_CALCULATORS = {"percentage_saving", "compressed_air_vfd"}


class DprAuditResult(BaseModel):
    dpr_id: str
    mode: str = "full"
    family: str
    dpr_savings: float
    found: bool  # the DPR's measure family is in the report, quantified or indicative
    quantified: bool = False
    agent_savings: float | None
    relative_error: float | None
    measures: int
    unsupported: int
    # Numeric calculator inputs the agent typed with an unchecked "stated:" source (free_inputs only).
    typed_inputs: int = 0
    seconds: float
    questions: int = 0
    facts_given: int = 0
    cost_usd: float | None = None
    consistent: bool | None = None  # the DPR has no `report:` flag (its own figures add up)


RESULTS_ROOT = Path(__file__).resolve().parents[2] / "results" / "dpr_audits"


def reproducible(record: DPRRecord) -> bool:
    """The DPR's own figures, run through its matched calculator, give its savings within 10%."""
    if not record.calculator_inputs or not record.annual_savings_value:
        return False
    if record.mapped_calculator in CIRCULAR_CALCULATORS:
        return False
    try:
        savings = calculators.run(record.mapped_calculator, record.calculator_inputs).outputs[
            "annual_cost_savings"
        ]
    except (KeyError, ValueError):
        return False
    error = relative_error(savings, record.annual_savings_value)
    return error is not None and error <= 0.10


def sample(records: list[DPRRecord], n: int | None = None) -> list[DPRRecord]:
    """Reproducible DPRs (all of them when n is None), one family at a time so a smaller sample has no
    dominant family. Deterministic."""
    by_family: dict[str, list[DPRRecord]] = defaultdict(list)
    for record in sorted(records, key=lambda r: r.dpr_id):
        if reproducible(record):
            by_family[record.technology].append(record)
    picked: list[DPRRecord] = []
    limit = n if n is not None else sum(len(v) for v in by_family.values())
    while len(picked) < limit and any(by_family.values()):
        for family in sorted(by_family):
            if by_family[family] and len(picked) < limit:
                picked.append(by_family[family].pop(0))
    return picked


def proposal_spec(record: DPRRecord, unit: UnitBaseline) -> list[SpotReading]:
    """The proposed system as a vendor quote would describe it: every DPR figure the unit left out that is
    not cost, finance or a result, labelled so the agent knows it is the proposal."""
    given = {r.parameter for r in unit.spot_readings}
    return [
        SpotReading(parameter=f"proposed spec: {i.name}", value=i.value, unit=i.unit)
        for i in record.inputs
        if i.role not in ("cost", "financial")
        and i.name not in given
        and not RESULT_NAME.search(i.name.lower())
    ]


def score(record: DPRRecord, report: AuditReport, seconds: float, mode: str = "full") -> DprAuditResult:
    # Families overlap at the edges (a biomass gasifier for power is a fuel switch and captive generation),
    # so a measure also matches when it ran the calculator the DPR's own method maps to.
    same_family = [
        m
        for m in report.measures
        if m.technology == record.technology
        or (m.calculator_name is not None and m.calculator_name == record.mapped_calculator)
    ]
    quantified = [m for m in same_family if m.annual_savings_value is not None]
    # The report is ranked by savings; the agent's headline figure for this family is its first one.
    agent_savings = quantified[0].annual_savings_value if quantified else None
    numbers = ("annual_savings_value", "investment", "payback_years", "irr", "co2_savings_tonnes_per_year")
    unsupported = sum(
        1
        for m in report.measures
        if m.calculation is None and any(getattr(m, f) is not None for f in numbers)
    )
    typed = sum(1 for m in report.measures for name in _typed_numbers(m))
    return DprAuditResult(
        dpr_id=record.dpr_id,
        mode=mode,
        family=record.technology,
        dpr_savings=record.annual_savings_value,
        found=bool(same_family),
        quantified=bool(quantified),
        agent_savings=agent_savings,
        relative_error=relative_error(agent_savings, record.annual_savings_value),
        measures=len(report.measures),
        unsupported=unsupported,
        typed_inputs=typed,
        seconds=round(seconds, 1),
        consistent=not report_inconsistent(record),
    )


def _typed_numbers(measure) -> list[str]:
    """Inputs with a "stated:" source whose value is a number. Text inputs (a fuel name, a unit) are left
    out: the default agent may already give those any label through constant:."""
    inputs = measure.calculation.inputs if measure.calculation else {}
    return [
        name
        for name, source in measure.input_sources.items()
        if source.startswith("stated:")
        and isinstance(inputs.get(name), int | float)
        and not isinstance(inputs.get(name), bool)
    ]


def _unit_for(record: DPRRecord, mode: str, llm) -> tuple[UnitBaseline, SimulatedAuditor | None]:
    unit = build_dpr_unit(record, screened_out(record, llm))
    if mode in ("spec", "price_shift"):
        unit = unit.model_copy(update={"spot_readings": unit.spot_readings + proposal_spec(record, unit)})
        return (_shift_prices(unit) if mode == "price_shift" else unit), None
    if mode == "full":
        return unit, None
    given, hidden = split_facts(unit.spot_readings)
    unit = unit.model_copy(update={"spot_readings": given})
    return unit, SimulatedAuditor(hidden, llm) if mode == "ask" else None


def _shift_prices(unit: UnitBaseline) -> UnitBaseline:
    readings = [
        r.model_copy(update={"value": r.value * PRICE_SHIFT})
        if PRICE_READING.search(f"{r.parameter} {r.unit}")
        else r
        for r in unit.spot_readings
    ]
    tariffs = [
        t.model_copy(update={"energy_rate_per_kwh": t.energy_rate_per_kwh * PRICE_SHIFT})
        if t.energy_rate_per_kwh
        else t
        for t in unit.tariffs
    ]
    return unit.model_copy(update={"spot_readings": readings, "tariffs": tariffs})


def price_response(results: list[DprAuditResult]) -> list[tuple[str, float]]:
    """(DPR, shifted / spec savings) for each DPR quantified in both modes; 1.2 means it calculated."""
    spec = {r.dpr_id: r.agent_savings for r in results if r.mode == "spec" and r.agent_savings}
    return [
        (r.dpr_id, r.agent_savings / spec[r.dpr_id])
        for r in results
        if r.mode == "price_shift" and r.agent_savings and r.dpr_id in spec
    ]


def _audit_one(
    record: DPRRecord, auditor: Auditor, out: Path | None, mode: str, llm
) -> DprAuditResult | None:
    raw_path = out / f"{mode}-{record.dpr_id}.json" if out else None
    unit, answerer = _unit_for(record, mode, llm)
    asked: list[str] = []

    def counted(questions: list[str]) -> list:
        asked.extend(questions)
        return answerer(questions)

    start = time.monotonic()
    try:
        report, cost = auditor(unit, record.cluster, counted if answerer else None)
    except Exception as exc:  # noqa: BLE001
        # One failed audit (a timeout, credit running out) is recorded and skipped, not fatal to the run.
        if out:
            out.mkdir(parents=True, exist_ok=True)
            (out / f"error-{mode}-{record.dpr_id}.txt").write_text(f"{type(exc).__name__}: {exc}")
        return None
    seconds = time.monotonic() - start
    result = score(record, report, seconds, mode)
    result.questions = len(asked)
    result.facts_given = len(answerer.answered) if answerer else 0
    result.cost_usd = cost
    if raw_path:
        # Everything needed to rescore later without rerunning: the DPR as it was, what the agent saw,
        # what it asked and was told, and its full report.
        out.mkdir(parents=True, exist_ok=True)
        raw = {
            "dpr": record.model_dump(),
            "mode": mode,
            "unit": unit.model_dump(),
            "hidden_facts": [r.model_dump() for r in answerer.hidden] if answerer else [],
            "questions": asked,
            "answers": [r.model_dump() for r in answerer.answered] if answerer else [],
            "report": report.model_dump(),
            "seconds": seconds,
            "cost_usd": cost,
        }
        raw_path.write_text(json.dumps(raw, indent=1, default=str))
    return result


def run(
    records: list[DPRRecord],
    auditor: Auditor,
    out: Path | None = None,
    mode: str = "full",
    llm=None,
    workers: int = 1,
) -> list[DprAuditResult]:
    """Audits each DPR's unit in this mode. With an out folder, audits whose raw file already exists are
    skipped, so an interrupted run resumes without paying twice."""
    return run_modes(records, auditor, out, [mode], llm, workers)


def run_modes(
    records: list[DPRRecord], auditor: Auditor, out: Path | None, modes: list[str], llm, workers: int
) -> list[DprAuditResult]:
    """Every (mode, DPR) audit through one pool, so no mode waits for another to finish."""
    todo = [
        (record, mode)
        for mode in modes
        for record in records
        if not (out and (out / f"{mode}-{record.dpr_id}.json").exists())
    ]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        done = list(pool.map(lambda job: _audit_one(job[0], auditor, out, job[1], llm), todo))
    return [r for r in done if r is not None]


def summary(results: list[DprAuditResult], within: tuple[float, ...] = (0.10, 0.25)) -> str:
    lines = _mode_table(results, within)
    consistent = [r for r in results if r.consistent]
    if consistent:
        lines += ["", "Self-consistent DPRs only (no `report:` flag: the expert's own figures add up):", ""]
        lines += _mode_table(consistent, within)
    ratio = memorisation_ratio(results)
    if ratio:
        lines += [
            "",
            f"Memorisation check: with every price ×{PRICE_SHIFT}, the agent's savings ÷ its spec-mode "
            f"savings for the same DPR has median {ratio[0]:.2f} (n={ratio[1]}). "
            "Recited figures would stay near 1.0.",
        ]
    lines += [
        "",
        "| mode | DPR | family | DPR savings | agent savings | error |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        if r.agent_savings is not None:
            agent = f"{r.agent_savings:,.0f}"
        else:
            agent = "indicative only" if r.found else "not proposed"
        error = f"{r.relative_error:.0%}" if r.relative_error is not None else "–"
        lines.append(f"| {r.mode} | {r.dpr_id} | {r.family} | {r.dpr_savings:,.0f} | {agent} | {error} |")
    return "\n".join(lines) + "\n"


def memorisation_ratio(results: list[DprAuditResult]) -> tuple[float, int] | None:
    """Median of price_shift ÷ spec agent savings over DPRs quantified in both modes, and how many."""
    spec = {r.dpr_id: r.agent_savings for r in results if r.mode == "spec" and r.agent_savings}
    ratios = [
        r.agent_savings / spec[r.dpr_id]
        for r in results
        if r.mode == "price_shift" and r.agent_savings is not None and r.dpr_id in spec
    ]
    return (median(ratios), len(ratios)) if ratios else None


def _mode_table(results: list[DprAuditResult], within: tuple[float, ...]) -> list[str]:
    bands = " | ".join(f"within {w:.0%}" for w in within)
    lines = [
        f"| mode | DPRs | found | quantified | {bands} | median error | unsupported | questions | s/audit |",
        "|---|---|---|---|" + "---|" * len(within) + "---|---|---|---|",
    ]
    for mode in MODES:
        rows = [r for r in results if r.mode == mode]
        if not rows:
            continue
        errors = [r.relative_error for r in rows]
        lines.append(
            f"| {mode} | {len(rows)} | {sum(r.found for r in rows)} | {sum(r.quantified for r in rows)} | "
            + "".join(f"{_share(share_within(errors, w))} | " for w in within)
            + f"{_share(_median(errors))} | "
            f"{sum(r.unsupported for r in rows)} | {sum(r.questions for r in rows)} | "
            f"{sum(r.seconds for r in rows) / len(rows):.0f} |"
        )
    return lines


def _median(errors: list[float | None]) -> float | None:
    known = sorted(e for e in errors if e is not None)
    return known[len(known) // 2] if known else None


def _share(value: float | None) -> str:
    return "–" if value is None else f"{value:.0%}"


def _live_auditor(review: bool, variant: str | None = None) -> Auditor:
    import os

    from agent.core import AGENT_MODEL, audit
    from agent.review import Reviewer
    from shared import ApiLLMClient

    def auditor(
        unit: UnitBaseline, exclude_cluster: str, answerer: Answerer | None
    ) -> tuple[AuditReport, float | None]:
        llm = ApiLLMClient(model=AGENT_MODEL, api_key=os.environ["OPENROUTER_API_KEY"])
        reviewer = Reviewer(llm) if review else None
        report = audit(
            unit,
            exclude_cluster=exclude_cluster,
            llm=llm,
            answerer=answerer,
            reviewer=reviewer,
            variant=variant,
        )
        return report, llm.total_cost_usd

    return auditor


def rescore(directory: Path) -> list[DprAuditResult]:
    """Recomputes every result from a run's raw files, against the DPR as it was at run time. Free."""
    results = []
    for path in sorted(directory.glob("*-dpr-*.json")):
        raw = json.loads(path.read_text())
        result = score(
            DPRRecord.model_validate(raw["dpr"]),
            AuditReport.model_validate(raw["report"]),
            raw["seconds"],
            raw["mode"],
        )
        result.questions = len(raw["questions"])
        result.facts_given = len(raw["answers"])
        result.cost_usd = raw.get("cost_usd")
        results.append(result)
    return results


def _write_results(out: Path, results: list[DprAuditResult], text: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.md").write_text(text)
    (out / "results.jsonl").write_text("\n".join(r.model_dump_json() for r in results) + "\n")


def _git_commit() -> str:
    import subprocess

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip()

    return git("rev-parse", "--short", "HEAD") + (
        " (uncommitted changes)" if git("status", "--porcelain") else ""
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dprs", type=Path, required=True)
    parser.add_argument("--n", type=int, help="audit this many DPRs (default: every eligible one)")
    parser.add_argument("--out", type=Path, help="run folder (default: results/dpr_audits/<time>/)")
    parser.add_argument("--resume", type=Path, help="finish an interrupted run in this folder")
    parser.add_argument("--workers", type=int, default=WORKERS, help="audits run at the same time")
    parser.add_argument("--live", action="store_true", help="run the agent (paid, about 3 cents a DPR)")
    parser.add_argument("--modes", nargs="+", choices=MODES, default=["full"])
    parser.add_argument("--review", action="store_true", help="a reviewer checks each audit's savings")
    parser.add_argument(
        "--variant", help="an ablation of the agent: no_retrieval, free_inputs or no_calculators"
    )
    parser.add_argument("--rescore", type=Path, help="recompute a past run's results from its raw files")
    parser.add_argument("--within", type=float, nargs="+", default=[0.10, 0.25], help="error bands")
    args = parser.parse_args()

    if args.rescore:
        results = rescore(args.rescore)
        text = summary(results, tuple(args.within))
        print(text)
        if args.out:
            _write_results(args.out, results, text)
            print(f"wrote {args.out / 'summary.md'} and {args.out / 'results.jsonl'}")
        return
    picked = sample(read_jsonl(args.dprs, DPRRecord), args.n)
    if not args.live:
        for record in picked:
            print(record.technology, record.dpr_id)
        print(f"{len(picked)} DPRs would be audited; add --live to run the agent.")
        return
    # Screens the units for proposal figures and plays the auditor in ask mode.
    import os
    from datetime import UTC, datetime

    from agent.core import AGENT_MODEL
    from agent.variants import check
    from shared import ApiLLMClient

    check(args.variant)  # a typo fails here, before any audit is paid for
    started = datetime.now(UTC)
    out = args.resume or args.out or RESULTS_ROOT / started.strftime("%Y%m%d-%H%M%S")
    llm = ApiLLMClient(model="anthropic/claude-haiku-5.5", api_key=os.environ["OPENROUTER_API_KEY"])
    auditor = _live_auditor(args.review, args.variant)
    run_modes(picked, auditor, out, args.modes, llm, args.workers)
    # Scored from the raw files, so a resumed run's summary covers the audits from before the interruption.
    results = rescore(out)
    text = summary(results, tuple(args.within))
    print(text)
    _write_results(out, results, text)
    meta = {
        "started": started.isoformat(),
        "finished": datetime.now(UTC).isoformat(),
        "git_commit": _git_commit(),
        "agent_model": AGENT_MODEL,
        "helper_model": llm.model,
        "modes": args.modes,
        "review": args.review,
        "variant": args.variant,
        "dpr_ids": [r.dpr_id for r in picked],
        "audits": len(results),
        "failed": sorted(p.name for p in out.glob("error-*.txt")),
        "agent_cost_usd": sum(r.cost_usd or 0 for r in results),
        # This invocation's spend on the screen and the simulated auditor; a resumed run records its own.
        "helper_cost_usd": llm.total_cost_usd,
        "resumed": bool(args.resume),
    }
    (out / "run_meta.json").write_text(json.dumps(meta, indent=1))
    print(f"raw results in {out}")


if __name__ == "__main__":
    main()
