"""Leave-one-cluster-out harness for Tasks 1-3: for each held-out cluster, run every
baseline plus the real pipeline, score with metrics.py, and return one results table
per task. Methods whose component isn't built yet are skipped with a note, never crashed.
"""

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from statistics import fmean, median
from types import SimpleNamespace

import calculators
from contracts import AuditReport, DPRRecord, UnitBaseline
from shared import LLMClient

from evaluation import baselines
from evaluation.metrics import (
    agreement,
    bootstrap_ci,
    coverage,
    holm,
    mape,
    normalised_recall_at_k,
    oracle_recall_at_k,
    paired_bootstrap,
    payback_class,
    precision_at_k,
    r_precision,
    recall_at_k,
    relative_error,
    share_within,
    sign_flip_p,
    tail_recall_at_k,
)
from evaluation.profiles import TECHNOLOGY_CALCULATORS
from evaluation.splits import Fold, loco_folds

# A pipeline may also return the agent's ranking of every family, scored in Task 1 as agent_shortlist.
Pipeline = Callable[[UnitBaseline, str], AuditReport | tuple[AuditReport, list[str]]]
Table = dict[str, dict[str, float | None]]


@dataclass
class HarnessResult:
    task1: Table = field(default_factory=dict)
    task2: Table = field(default_factory=dict)
    task3: Table = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    # Every prediction behind the tables, so any metric can be recomputed later without a rerun.
    task1_rows: list[dict] = field(default_factory=list)
    task2_rows: list[dict] = field(default_factory=list)


def _mean(values: list[float | None]) -> float | None:
    known = [v for v in values if v is not None]
    return fmean(known) if known else None


def _dedup_technologies(proposals: list) -> list[str]:
    return list(dict.fromkeys(p.technology for p in proposals))


class _Runner:
    """Runs one method, turning 'component not built yet' into a skip with one note."""

    def __init__(self, notes: list[str]) -> None:
        self.notes = notes
        self.skipped: set[str] = set()

    def run(self, method: str, context: str, fn: Callable[[], list]) -> list | None:
        if method in self.skipped:
            return None
        try:
            return fn()
        except (NotImplementedError, ImportError) as e:
            self.skipped.add(method)
            self.notes.append(f"{method}: not available yet ({type(e).__name__}: {e})")
            return None
        except Exception as e:
            self.notes.append(f"{method} on {context}: {type(e).__name__}: {e}; scored as empty")
            return []


def _fold_methods(
    fold: Fold,
    unit: UnitBaseline | None,
    units: dict[str, UnitBaseline],
    pipeline: Pipeline | None,
    llm: LLMClient | None,
    replayed: dict[str, dict[str, list[str]]],
) -> dict[str, Callable[[], list]]:
    """Every method that can run on this fold, as zero-argument calls (run later, guarded)."""
    methods: dict[str, Callable[[], list]] = {
        "most_popular": lambda: baselines.most_popular_baseline(fold.train)
    }
    if unit is None:
        return methods
    train_units = {c: u for c, u in units.items() if c != fold.held_out}
    allowed = sorted(TECHNOLOGY_CALCULATORS)
    methods["nearest_cluster_copy"] = lambda: baselines.nearest_cluster_copy_baseline(unit, fold.train)
    if train_units:
        methods["trained_classifier"] = lambda: baselines.trained_classifier_baseline(
            unit, fold.train, train_units
        )
    if llm is not None:
        methods["closed_book_llm"] = lambda: baselines.closed_book_llm_baseline(unit, llm, allowed)
        methods["llm_arithmetic"] = lambda: baselines.llm_arithmetic_baseline(unit, llm, allowed)
    for method, by_cluster in replayed.items():
        if fold.held_out in by_cluster:
            # Ranked technologies saved by an earlier (paid) run: enough for Task 1, not for savings.
            ranked = by_cluster[fold.held_out]
            methods.setdefault(method, lambda ranked=ranked: [SimpleNamespace(technology=t) for t in ranked])
    if pipeline is not None:
        # One agent run serves both rows: its measures (pipeline) and its full ranking (agent_shortlist).
        run = cache(lambda: _report_and_ranking(pipeline(unit, fold.held_out)))
        methods["pipeline"] = lambda: run()[0].measures
        methods["agent_shortlist"] = lambda: (
            [SimpleNamespace(technology=t) for t in run()[1]] if run()[1] else None
        )
    return methods


def _report_and_ranking(output: AuditReport | tuple[AuditReport, list[str]]) -> tuple[AuditReport, list[str]]:
    return output if isinstance(output, tuple) else (output, [])


def run_harness(
    records: list[DPRRecord],
    clusters: list[str],
    units: dict[str, UnitBaseline] | None = None,
    pipeline: Pipeline | None = None,
    llm: LLMClient | None = None,
    k: int = 3,
    replayed: dict[str, dict[str, list[str]]] | None = None,
) -> HarnessResult:
    """`replayed` gives, per method and held-out cluster, a ranking saved by an earlier run; those methods
    are scored on Task 1 only, so a paid method can be re-scored for free."""
    replayed = replayed or {}
    result = HarnessResult()
    notes = result.notes
    runner = _Runner(notes)
    folds = loco_folds(records, clusters)
    if not units:
        notes.append(
            "no units given: nearest_cluster_copy, trained_classifier, the LLM baselines, the pipeline "
            "and Task 3 need a typical unit per cluster (--units)"
        )
    if llm is None and not replayed:
        notes.append("no LLM client given: closed_book_llm and llm_arithmetic are skipped")

    task1: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    task3: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    unsupported = Counter()
    fold_recall: dict[str, dict[str, float]] = defaultdict(dict)
    fold_rprec: dict[str, dict[str, float]] = defaultdict(dict)

    for fold in folds:
        held = fold.held_out
        relevant = {r.technology for r in fold.test}
        train_techs = baselines.most_popular_baseline(fold.train)
        known = {r.technology for r in fold.train}
        common = set(_dedup_technologies(train_techs)[:k])
        unseen = sorted(relevant - known)
        if unseen:
            notes.append(f"cluster {held}: {unseen} never appear in the training clusters")

        unit = (units or {}).get(held)
        if units and unit is None:
            notes.append(f"cluster {held}: no unit given, unit-based methods skip this fold")
        methods = _fold_methods(fold, unit, units or {}, pipeline, llm, replayed)

        expert_savings = {
            t: median(vals)
            for t in relevant
            if (
                vals := [
                    r.annual_savings_value
                    for r in fold.test
                    if r.technology == t and r.annual_savings_value is not None
                ]
            )
        }
        for method, fn in methods.items():
            proposals = runner.run(method, f"cluster {held}", fn)
            if proposals is None:
                continue
            ranked = _dedup_technologies(proposals)
            result.task1_rows.append(
                {"cluster": held, "method": method, "ranked": ranked, "relevant": sorted(relevant)}
            )
            scores = task1[method]
            scores["recall"].append(recall_at_k(ranked, relevant, k))
            fold_recall[method][held] = recall_at_k(ranked, relevant, k)
            scores["precision"].append(precision_at_k(ranked, relevant, k))
            scores["tail_recall"].append(tail_recall_at_k(ranked, relevant, common, k))
            scores["normalised_recall"].append(normalised_recall_at_k(ranked, relevant, k))
            scores["r_precision"].append(r_precision(ranked, relevant))
            fold_rprec[method][held] = r_precision(ranked, relevant)
            if unit is None or method in replayed or method == "agent_shortlist":
                continue

            t3 = task3[method]
            t3["recall"].append(recall_at_k(ranked, relevant, k))
            first_by_tech = {}
            for p in proposals:
                first_by_tech.setdefault(p.technology, p)
            for tech in ranked[:k]:
                if tech in relevant:
                    t3["errors"].append(
                        relative_error(first_by_tech[tech].annual_savings_value, expert_savings.get(tech))
                    )
            if method == "pipeline":
                stated = [m for m in proposals if m.annual_savings_value is not None]
                unsupported["claims"] += sum(1 for m in stated if m.calculation is None)
                unsupported["measures"] += len(stated)

        # The ceiling: an oracle ranks exactly the expert's measures, so it misses only what k cuts off.
        task1["oracle"]["recall"].append(oracle_recall_at_k(relevant, k))
        task1["oracle"]["normalised_recall"].append(normalised_recall_at_k(sorted(relevant), relevant, k))
        task1["oracle"]["r_precision"].append(r_precision(sorted(relevant), relevant))

    for method, scores in task1.items():
        if method in runner.skipped:
            continue
        recalls = [v for v in scores["recall"] if v is not None]
        ci = bootstrap_ci(recalls)
        normalised_ci = bootstrap_ci([v for v in scores["normalised_recall"] if v is not None])
        rprec_ci = bootstrap_ci([v for v in scores["r_precision"] if v is not None])
        result.task1[method] = {
            f"recall@{k}": _mean(scores["recall"]),
            f"precision@{k}": _mean(scores["precision"]),
            f"tail_recall@{k}": _mean(scores["tail_recall"]),
            "clusters": float(len(scores["recall"])),
            f"recall@{k}_ci_low": ci[0] if ci else None,
            f"recall@{k}_ci_high": ci[1] if ci else None,
            f"normalised_recall@{k}": _mean(scores["normalised_recall"]),
            f"normalised_recall@{k}_ci_low": normalised_ci[0] if normalised_ci else None,
            f"normalised_recall@{k}_ci_high": normalised_ci[1] if normalised_ci else None,
            "r_precision": _mean(scores["r_precision"]),
            "r_precision_ci_low": rprec_ci[0] if rprec_ci else None,
            "r_precision_ci_high": rprec_ci[1] if rprec_ci else None,
        }
        if method != "oracle":
            result.task1[method].update(
                _versus(method, "most_popular", "popular", fold_recall, f"recall@{k}")
            )
        if method in ("pipeline", "agent_shortlist"):
            # The paper must say whether the agent differs from the best non-LLM method.
            for folds_scored, label in ((fold_recall, f"recall@{k}"), (fold_rprec, "r_precision")):
                result.task1[method].update(
                    _versus(method, "trained_classifier", "classifier", folds_scored, label)
                )
    _holm_adjust(result.task1, k)
    for method, t3 in task3.items():
        if method in runner.skipped:
            continue
        row = {
            f"recall@{k}": _mean(t3["recall"]),
            "clusters": float(len(t3["recall"])),
            "within_25pct": share_within(t3["errors"], 0.25),
            "mape": mape(t3["errors"]),
        }
        if method == "pipeline":
            row["unsupported_claim_rate"] = (
                unsupported["claims"] / unsupported["measures"] if unsupported["measures"] else None
            )
        result.task3[method] = row

    if replayed:
        names = ", ".join(sorted(replayed))
        notes.append(f"{names}: Task 1 replayed from saved rankings; Task 3 needs a rerun")
    result.task2 = _task2(folds, llm, runner, result.task2_rows)
    return result


def _holm_adjust(task1: Table, k: int) -> None:
    """Every method is compared with most_popular, so the permutation p-values are Holm-adjusted together."""
    key = f"recall@{k}_vs_popular_sign_flip_p"
    raw = {m: row[key] for m, row in task1.items() if row.get(key) is not None}
    for method, adjusted in holm(raw).items():
        task1[method][f"recall@{k}_vs_popular_holm_p"] = adjusted


def _versus(method: str, baseline: str, name: str, by_fold: dict[str, dict[str, float]], label: str) -> dict:
    """Paired bootstrap and sign-flip test of one per-fold score against a baseline, over the folds both
    scored."""
    if method in (baseline, "oracle") or baseline not in by_fold:
        return {}
    shared_folds = [c for c in by_fold[method] if c in by_fold[baseline]]
    ours = [by_fold[method][c] for c in shared_folds]
    theirs = [by_fold[baseline][c] for c in shared_folds]
    test = paired_bootstrap(ours, theirs)
    if test is None:
        return {}
    diff, low, high, p = test
    return {
        f"{label}_vs_{name}_sign_flip_p": sign_flip_p(ours, theirs),
        f"{label}_vs_{name}": diff,
        f"{label}_vs_{name}_ci_low": low,
        f"{label}_vs_{name}_ci_high": high,
        f"{label}_vs_{name}_p": p,
    }


def _calculator_prediction(record: DPRRecord) -> DPRRecord:
    if not record.calculator_inputs:
        raise ValueError(record.calculator_inputs_note or "no calculator inputs mapped for this DPR")
    calc = calculators.run(record.mapped_calculator or record.calculator_name, dict(record.calculator_inputs))
    savings = calc.outputs.get("annual_cost_savings")
    payback = record.investment / savings if savings and record.investment is not None else None
    return record.model_copy(update={"annual_savings_value": savings, "payback_years": payback})


def _task2(folds, llm: LLMClient | None, runner: _Runner, rows: list[dict]) -> Table:
    predictions: dict[str, list[DPRRecord | None]] = defaultdict(list)
    actuals: list[DPRRecord] = []
    calculators_available = True
    excluded: dict[str, int] = defaultdict(int)
    for fold in folds:
        for record in fold.test:
            # A saving that is not energy, or a DPR missing a figure every method needs, says nothing about
            # any method here; it is counted and reported, not scored.
            if record.calculator_status in ("out_of_scope", "incomplete"):
                excluded[record.calculator_status] += 1
                continue
            actuals.append(record)
            predictions["copy_median_savings"].append(baselines.copy_median_savings(record, fold.train))
            if calculators_available:
                try:
                    predictions["calculators"].append(_calculator_prediction(record))
                except NotImplementedError as e:
                    calculators_available = False
                    runner.notes.append(f"calculators: not available yet (NotImplementedError: {e})")
                except Exception as e:
                    # KeyError (unknown calculator) / ValueError (missing inputs) are expected misses.
                    runner.notes.append(f"calculators: {record.dpr_id}: {type(e).__name__}: {e}")
                    predictions["calculators"].append(None)
            if llm is not None:
                out = runner.run(
                    "llm_arithmetic",
                    record.dpr_id,
                    lambda r=record: [baselines.llm_arithmetic_for_record(r, llm)],
                )
                if out is not None:
                    predictions["llm_arithmetic"].append(out[0] if out else None)
    if not calculators_available:
        predictions.pop("calculators", None)
    for status, count in sorted(excluded.items()):
        runner.notes.append(f"task 2: {count} DPRs excluded as {status}")

    for method, preds in predictions.items():
        for p, a in zip(preds, actuals, strict=True):
            rows.append(
                {
                    "dpr_id": a.dpr_id,
                    "method": method,
                    "calculator": a.mapped_calculator,
                    "predicted": p.annual_savings_value if p else None,
                    "actual": a.annual_savings_value,
                }
            )
    table: Table = {}
    for method, preds in predictions.items():
        if method in runner.skipped:
            continue
        errors = [
            relative_error(p.annual_savings_value if p else None, a.annual_savings_value)
            for p, a in zip(preds, actuals, strict=True)
        ]
        table[method] = {
            "dprs": float(len(actuals)),
            "coverage": coverage([p.annual_savings_value if p else None for p in preds]),
            "payback_class_agreement": agreement(
                [payback_class(p.payback_years) if p else None for p in preds],
                [payback_class(a.payback_years) for a in actuals],
            ),
            "within_10pct": share_within(errors, 0.10),
            "within_25pct": share_within(errors, 0.25),
            "mape": mape(errors),
        }
        # 121 of 277 real DPRs fail their own checks (a `report:` flag: e.g. the payback doesn't recompute
        # from the report's numbers), so agreement is also reported where the expert is self-consistent.
        keep = [not report_inconsistent(a) for a in actuals]
        consistent = [e for e, ok in zip(errors, keep, strict=True) if ok]
        table[method]["consistent_dprs"] = float(len(consistent))
        table[method]["within_10pct_consistent"] = share_within(consistent, 0.10)
        table[method]["within_25pct_consistent"] = share_within(consistent, 0.25)
        table[method]["payback_class_agreement_consistent"] = agreement(
            [payback_class(p.payback_years) if p else None for p, ok in zip(preds, keep, strict=True) if ok],
            [payback_class(a.payback_years) for a, ok in zip(actuals, keep, strict=True) if ok],
        )
    return table


def report_inconsistent(record: DPRRecord) -> bool:
    """The DPR's own figures don't add up: the data pipeline gave it a `report:` flag."""
    return any(flag.startswith("report:") for flag in record.flags)
