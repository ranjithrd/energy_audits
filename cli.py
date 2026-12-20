"""Single entry point for every repo task — run `uv run python cli.py <command>`.

The README points here instead of listing raw `uv run ...` commands,
so there's one place to update if a tool or path changes.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# WeasyPrint (the audit PDF) loads pango through the dynamic loader, which doesn't search Homebrew on macOS.
if sys.platform == "darwin" and Path("/opt/homebrew/lib").exists():
    os.environ.setdefault("DYLD_FALLBACK_LIBRARY_PATH", "/opt/homebrew/lib")
DEFAULT_DPRS = ROOT / "packages" / "data_pipeline" / "data" / "handover" / "dpr_records.jsonl"
DEFAULT_BASELINES = ROOT / "packages" / "evaluation" / "results" / "clusters" / "20261108-114027-baselines"
DEFAULT_UNITS = ROOT / "sample_data" / "units" / "test_cluster_units.jsonl"


def run(*args: str) -> int:
    print("$ " + " ".join(args))
    return subprocess.run(args, cwd=ROOT).returncode


def cmd_setup(_: argparse.Namespace) -> int:
    return run("uv", "sync", "--all-packages")


def cmd_test(args: argparse.Namespace) -> int:
    target = f"packages/{args.package}" if args.package else "."
    return run("uv", "run", "pytest", target, *args.pytest_args)


def cmd_lint(args: argparse.Namespace) -> int:
    return run("uv", "run", "ruff", "check", ".", *(["--fix"] if args.fix else []))


def cmd_format(_: argparse.Namespace) -> int:
    return run("uv", "run", "ruff", "format", ".")


def cmd_check(_: argparse.Namespace) -> int:
    """What CI runs: lint then the full test suite."""
    return cmd_lint(argparse.Namespace(fix=False)) or run("uv", "run", "pytest")


def cmd_agent(args: argparse.Namespace) -> int:
    # Chat audits in the web app replay stored samples unless --live asks for the real (paid) agent.
    os.environ["AUDIT_ENGINE"] = "live" if getattr(args, "live", False) else "replay"
    return run(
        "uv",
        "run",
        "uvicorn",
        "agent.api:app",
        "--reload",
        "--app-dir",
        "packages/agent/src",
    )


WEB = ROOT / "packages" / "web"


def cmd_web(args: argparse.Namespace) -> int:
    """The web app's dev server, plus the API it talks to unless --no-api (when it already runs)."""
    if not (WEB / "node_modules").exists() and (code := run("npm", "install", "--prefix", str(WEB))):
        return code
    run("node", str(WEB / "scripts" / "copy-fonts.mjs"))
    api = None
    if not args.no_api:
        os.environ["AUDIT_ENGINE"] = "live" if args.live else "replay"
        api = subprocess.Popen(
            ["uv", "run", "uvicorn", "agent.api:app", "--app-dir", "packages/agent/src"], cwd=ROOT
        )
    try:
        return run("npm", "run", "dev", "--prefix", str(WEB))
    finally:
        if api:
            api.terminate()


def cmd_web_build(_: argparse.Namespace) -> int:
    """Type-checks and bundles the web app, as CI would."""
    return run("npm", "run", "build", "--prefix", str(WEB))


def cmd_serve(args: argparse.Namespace) -> int:
    """The built web app and its API on one port, as deployed (build first with web-build)."""
    os.environ["AUDIT_ENGINE"] = "replay" if args.replay else "live"
    return run(
        "uv", "run", "uvicorn", "agent.serve:app", "--app-dir", "packages/agent/src",
        "--host", args.host, "--port", str(args.port),
    )  # fmt: skip


def cmd_app(_: argparse.Namespace) -> int:
    return run("uv", "run", "streamlit", "run", "packages/app/src/app/streamlit_app.py")


def cmd_evaluate(args: argparse.Namespace) -> int:
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "evaluation.evaluate",
        "--dprs",
        args.dprs,
        *(["--units", args.units] if args.units else []),
        *(["--out", args.out] if args.out else []),
        "--k",
        str(args.k),
        *(["--live"] if args.live else []),
        *(["--llm-baselines"] if args.llm_baselines else []),
        *(["--rescore", args.rescore, "--baselines", args.baselines] if args.rescore else []),
    )


def cmd_extract_manuals(args: argparse.Namespace) -> int:
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "data_pipeline.extraction.manual_run",
        "--manuals-dir",
        args.manuals_dir,
        "--out",
        args.out,
        "--budget-usd",
        str(args.budget_usd),
        "--only",
        args.only,
    )


def cmd_review(args: argparse.Namespace) -> int:
    return run("uv", "run", "python", "-m", "data_pipeline.extraction.review", *args.review_args)


def cmd_build_handover(args: argparse.Namespace) -> int:
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "data_pipeline.extraction.handover",
        "--extraction-root",
        args.extraction_root,
        "--data-root",
        args.data_root,
        "--out",
        args.out,
    )


def cmd_map_calc_inputs(args: argparse.Namespace) -> int:
    extra = ["--limit", str(args.limit)] if args.limit else []
    extra += ["--budget-usd", str(args.budget_usd)]
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "data_pipeline.extraction.calc_inputs",
        "--dprs",
        str(DEFAULT_DPRS),
        "--extraction-root",
        args.extraction_root,
        *extra,
    )


def cmd_record_demo_audits(_: argparse.Namespace) -> int:
    """Re-runs the web app's spec/full/ask demo audits with their full step log (paid, a few cents)."""
    out = ROOT / "sample_data" / "demo_audits"
    return run(
        "uv", "run", "python", "-m", "evaluation.demo_audits", "--dprs", str(DEFAULT_DPRS), "--out", str(out)
    )  # fmt: skip


def cmd_evaluate_dpr_audits(args: argparse.Namespace) -> int:
    extra = ["--live"] if args.live else []
    extra += ["--out", args.out] if args.out else []
    extra += ["--modes", *args.modes]
    extra += ["--review"] if args.review else []
    extra += ["--variant", args.variant] if args.variant else []
    extra += ["--rescore", args.rescore] if args.rescore else []
    extra += ["--within", *map(str, args.within)] if args.within else []
    extra += ["--resume", args.resume] if args.resume else []
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "evaluation.dpr_audits",
        "--dprs",
        str(DEFAULT_DPRS),
        *(["--n", str(args.n)] if args.n else []),
        *extra,
    )


def cmd_build_index(_: argparse.Namespace) -> int:
    return run("uv", "run", "python", "-m", "retrieval.build")


def cmd_build_units(_: argparse.Namespace) -> int:
    return run("uv", "run", "python", "-m", "data_pipeline.units")


def cmd_compare_dpr_runs(args: argparse.Namespace) -> int:
    extra = [f"--run={r}" for r in args.run] + ["--baseline", args.baseline]
    extra += ["--out", args.out] if args.out else []
    return run("uv", "run", "python", "-m", "evaluation.ablation", *extra)


def cmd_extract_dprs(args: argparse.Namespace) -> int:
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "data_pipeline.extraction.run",
        "--cluster-dir",
        args.cluster_dir,
        "--out",
        args.out,
        "--budget-usd",
        str(args.budget_usd),
        "--only",
        args.only,
    )


def cmd_score_dpr(args: argparse.Namespace) -> int:
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "data_pipeline.extraction.score",
        "--truth",
        args.truth,
        "--extraction",
        args.extraction,
    )


def cmd_title_coverage(_: argparse.Namespace) -> int:
    return run(
        "uv",
        "run",
        "python",
        "-m",
        "data_pipeline.title_coverage",
        "packages/data_pipeline/data/sameeeksha_dpr_links.json",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("setup", help="uv sync the whole workspace").set_defaults(func=cmd_setup)

    p_test = sub.add_parser("test", help="run tests (all packages, or one with --package)")
    p_test.add_argument("--package", help="e.g. calculators, agent, retrieval")
    p_test.add_argument("pytest_args", nargs=argparse.REMAINDER, help="extra args passed to pytest")
    p_test.set_defaults(func=cmd_test)

    p_lint = sub.add_parser("lint", help="ruff check")
    p_lint.add_argument("--fix", action="store_true", help="apply ruff's auto-fixes")
    p_lint.set_defaults(func=cmd_lint)

    sub.add_parser("format", help="ruff format").set_defaults(func=cmd_format)

    sub.add_parser("check", help="what CI runs: lint + full test suite").set_defaults(func=cmd_check)

    p_agent = sub.add_parser("agent", help="run the agent's FastAPI service with autoreload")
    p_agent.add_argument("--live", action="store_true", help="web chat audits run the real agent (paid)")
    p_agent.set_defaults(func=cmd_agent)

    p_web = sub.add_parser("web", help="run the web app (and its API) at http://localhost:5173")
    p_web.add_argument("--live", action="store_true", help="chat audits run the real agent (paid)")
    p_web.add_argument("--no-api", action="store_true", help="don't start the API (already running)")
    p_web.set_defaults(func=cmd_web)
    sub.add_parser("web-build", help="type-check and bundle the web app").set_defaults(func=cmd_web_build)
    p = sub.add_parser("serve", help="web app + API on one port (live agent unless --replay)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=11500)
    p.add_argument("--replay", action="store_true", help="replay stored samples instead of paid LLM calls")
    p.set_defaults(func=cmd_serve)

    sub.add_parser("app", help="run the Streamlit demo app").set_defaults(func=cmd_app)

    p_eval = sub.add_parser("evaluate", help="run the evaluation harness CLI")
    p_eval.add_argument("--dprs", default=str(DEFAULT_DPRS), help="path to a DPRRecord .jsonl file")
    p_eval.add_argument("--units", default=str(DEFAULT_UNITS), help="UnitBaseline .jsonl, one per cluster")
    p_eval.add_argument("--out", help="directory to write results.json/.md and task CSVs")
    p_eval.add_argument("--k", type=int, default=3, help="top-k cutoff for recall/precision")
    p_eval.add_argument("--live", action="store_true", help="also run the agent (paid API calls)")
    p_eval.add_argument(
        "--llm-baselines", action="store_true", help="also run the model-only baselines (paid)"
    )
    p_eval.add_argument(
        "--rescore", help="re-score a committed cluster run from its agent_reports/, no agent or LLM calls"
    )
    p_eval.add_argument(
        "--baselines",
        default=str(DEFAULT_BASELINES),
        help="with --rescore: the baselines run whose LLM baselines' Task 1 rankings are replayed",
    )
    p_eval.set_defaults(func=cmd_evaluate)

    p_extract = sub.add_parser("extract-dprs", help="LLM-extract and auto-check one DPR cluster folder")
    p_extract.add_argument("--cluster-dir", required=True)
    p_extract.add_argument("--out", required=True)
    p_extract.add_argument("--budget-usd", type=float, default=2.0)
    p_extract.add_argument("--only", default="*", help="filename glob, for piloting single reports")
    p_extract.set_defaults(func=cmd_extract_dprs)

    p_manuals = sub.add_parser("extract-manuals", help="LLM-extract and auto-check the full cluster manuals")
    p_manuals.add_argument("--manuals-dir", required=True)
    p_manuals.add_argument("--out", required=True)
    p_manuals.add_argument("--budget-usd", type=float, required=True)
    p_manuals.add_argument("--only", default="*", help="filename glob, for piloting single manuals")
    p_manuals.set_defaults(func=cmd_extract_manuals)

    p_handover = sub.add_parser(
        "build-handover", help="write dpr_records.jsonl, manual_measures.jsonl and coverage (no LLM calls)"
    )
    p_handover.add_argument("--extraction-root", required=True)
    p_handover.add_argument("--data-root", required=True, help="folder holding dprs/ and manuals/")
    p_handover.add_argument("--out", default="packages/data_pipeline/data/handover")
    p_handover.set_defaults(func=cmd_build_handover)

    p_dpr_eval = sub.add_parser(
        "evaluate-dpr-audits",
        help="Task 3 on real data: audit units built from single DPRs and compare with those DPRs",
    )
    p_dpr_eval.add_argument("--n", type=int, help="how many DPRs to audit (default: every eligible one)")
    p_dpr_eval.add_argument("--resume", help="finish an interrupted run in this folder")
    p_dpr_eval.add_argument("--out", help="directory for units, reports and summary.md")
    p_dpr_eval.add_argument("--live", action="store_true", help="run the agent (paid, about 3 cents a DPR)")
    p_dpr_eval.add_argument(
        "--modes",
        nargs="+",
        default=["full"],
        help="full, thin (rated sizes and prices only), ask (thin + Q&A)",
    )
    p_dpr_eval.add_argument("--review", action="store_true", help="a reviewer checks each audit's savings")
    p_dpr_eval.add_argument(
        "--variant",
        choices=["no_retrieval", "free_inputs", "no_calculators"],
        help="ablation: run the agent without one component",
    )
    p_dpr_eval.add_argument("--rescore", help="recompute a past run's results from its raw files (free)")
    p_dpr_eval.add_argument("--within", type=float, nargs="+", help="error bands, e.g. 0.1 0.25 0.5")
    p_dpr_eval.set_defaults(func=cmd_evaluate_dpr_audits)
    p = sub.add_parser(
        "compare-dpr-runs",
        help="compare Task 3 runs on their shared DPRs (ablations, reruns), with paired McNemar tests (free)",
    )
    p.add_argument("--run", action="append", required=True, help="label=run folder; repeat for each run")
    p.add_argument("--baseline", required=True, help="the run label the others are tested against")
    p.add_argument("--out", help="also write the table to this file")
    p.set_defaults(func=cmd_compare_dpr_runs)
    p = sub.add_parser("record-demo-audits", help="re-run the web app's demo audits with their step logs")
    p.set_defaults(func=cmd_record_demo_audits)

    p_map = sub.add_parser(
        "map-calc-inputs",
        help="arrange each DPR's figures as its calculator's inputs, for Task 2 (Haiku, paid once, cached); "
        "then re-run build-handover",
    )
    p_map.add_argument("--extraction-root", required=True)
    p_map.add_argument("--limit", type=int, help="map only the first N DPRs")
    p_map.add_argument(
        "--budget-usd", type=float, default=6.5, help="stop once the spend ledger reaches this"
    )
    p_map.set_defaults(func=cmd_map_calc_inputs)

    p_index = sub.add_parser(
        "build-index", help="build the retrieval index from the handover files (no API calls)"
    )
    p_index.set_defaults(func=cmd_build_index)

    p_units = sub.add_parser("build-units", help="build test-cluster UnitBaselines from DPR baseline figures")
    p_units.set_defaults(func=cmd_build_units)

    p_review = sub.add_parser(
        "review-sample", help="build the human-check page (build ...) or score its verdicts (score ...)"
    )
    p_review.add_argument("review_args", nargs=argparse.REMAINDER)
    p_review.set_defaults(func=cmd_review)

    p_score = sub.add_parser("score-dpr", help="score one extraction against a hand-read ground truth")
    p_score.add_argument("--truth", required=True)
    p_score.add_argument("--extraction", required=True)
    p_score.set_defaults(func=cmd_score_dpr)

    p_cov = sub.add_parser("title-coverage", help="estimate calculator coverage per cluster from titles")
    p_cov.set_defaults(func=cmd_title_coverage)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
