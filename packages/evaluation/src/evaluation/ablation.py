"""Compares Task 3 runs on the DPRs they share: the full agent against its ablations, and against an earlier
run of itself, whose difference is the run-to-run noise any ablation effect has to exceed.

Each run is rescored from its raw files. Per mode, only DPRs present in every run are compared, so the
183-DPR final run can stand beside a 50-DPR ablation. Outcomes are paired by DPR, so each run is tested
against the baseline with an exact McNemar test on "within 10%".

Run with: uv run python cli.py compare-dpr-runs --run full=<dir> --run no_retrieval=<dir> --baseline full
"""

import argparse
from pathlib import Path

from evaluation.dpr_audits import MODES, DprAuditResult, rescore
from evaluation.metrics import mcnemar_p, share_within, wilson_interval

WITHIN = 0.10


def _within(result: DprAuditResult, tol: float) -> bool:
    return result.relative_error is not None and result.relative_error <= tol


def compare(runs: dict[str, list[DprAuditResult]], baseline: str, tol: float = WITHIN) -> str:
    if baseline not in runs:
        raise ValueError(f"baseline {baseline!r} is not one of the runs {sorted(runs)}")
    lines: list[str] = []
    for mode in MODES:
        by_run = {label: {r.dpr_id: r for r in results if r.mode == mode} for label, results in runs.items()}
        by_run = {label: rows for label, rows in by_run.items() if rows}
        if baseline not in by_run:
            continue
        shared = sorted(set.intersection(*(set(rows) for rows in by_run.values())))
        if not shared:
            continue
        base = [_within(by_run[baseline][d], tol) for d in shared]
        lines += [
            f"### {mode}: {len(shared)} DPRs in every run",
            "",
            f"| run | found | quantified | within {tol:.0%} | 95% interval | median error | unsupported "
            f"| typed inputs | better / worse than {baseline} | McNemar p |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for label, rows in by_run.items():
            picked = [rows[d] for d in shared]
            hits = [_within(r, tol) for r in picked]
            low, high = wilson_interval(sum(hits), len(hits))
            errors = sorted(r.relative_error for r in picked if r.relative_error is not None)
            median = f"{errors[len(errors) // 2]:.0%}" if errors else "–"
            if label == baseline:
                versus, p = "–", "–"
            else:
                better = sum(1 for h, b in zip(hits, base, strict=True) if h and not b)
                worse = sum(1 for h, b in zip(hits, base, strict=True) if b and not h)
                versus, p = f"{better} / {worse}", f"{mcnemar_p(hits, base):.3f}"
            lines.append(
                f"| {label} | {sum(r.found for r in picked)} | {sum(r.quantified for r in picked)} | "
                f"{share_within([r.relative_error for r in picked], tol):.0%} | {low:.0%}–{high:.0%} | "
                f"{median} | {sum(r.unsupported for r in picked)} | {sum(r.typed_inputs for r in picked)} | "
                f"{versus} | {p} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", required=True, help="label=run folder; repeat per run")
    parser.add_argument("--baseline", required=True, help="the label the others are tested against")
    parser.add_argument("--within", type=float, default=WITHIN, help="error band for the test")
    parser.add_argument("--out", type=Path, help="also write the table here")
    args = parser.parse_args()
    runs = {}
    for spec in args.run:
        label, _, folder = spec.partition("=")
        runs[label] = rescore(Path(folder))
    text = compare(runs, args.baseline, args.within)
    print(text)
    if args.out:
        args.out.write_text(text)
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
