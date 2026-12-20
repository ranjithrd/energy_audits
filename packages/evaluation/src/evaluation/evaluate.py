"""CLI entry point: uv run python cli.py evaluate [--units ...] [--out results/] [--rescore <run dir>]"""

import argparse
import json
from pathlib import Path

from contracts import AuditReport, DPRRecord, UnitBaseline
from shared import read_jsonl

from evaluation.harness import HarnessResult, run_harness
from evaluation.report import to_markdown, write_report


def _agent_pipeline(raw_dir: Path | None):
    def pipeline(unit: UnitBaseline, exclude_cluster: str) -> tuple[AuditReport, list[str]]:
        # Imported lazily so an unfinished or broken agent is a skipped row, not a failed run.
        from agent.core import AuditRun

        run = AuditRun(unit, exclude_cluster)
        report = run.run()
        shortlist = run.shortlist()
        if raw_dir:
            # Kept so the agent's rows can be rescored at other thresholds without paying for a rerun.
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / f"{exclude_cluster}.json").write_text(
                json.dumps(
                    {"unit": unit.model_dump(), "report": report.model_dump(), "shortlist": shortlist},
                    indent=1,
                    default=str,
                )
            )
        return report, shortlist

    return pipeline


# Baselines that need a paid model: a re-score replays their saved rankings instead of rerunning them.
PAID_BASELINES = ("closed_book_llm", "llm_arithmetic")


def rescore(run_dir: Path, records: list[DPRRecord], baselines_dir: Path | None, k: int = 3) -> HarnessResult:
    """Rebuilds a cluster run's tables with no agent or LLM calls: the agent's saved reports stand in for
    the pipeline (and their units for the cluster units), the free baselines rerun, and the paid baselines'
    Task 1 rankings are replayed from the baselines run's per-record rows."""
    saved = {
        path.stem: json.loads(path.read_text()) for path in sorted((run_dir / "agent_reports").glob("*.json"))
    }
    units = {cluster: UnitBaseline.model_validate(raw["unit"]) for cluster, raw in saved.items()}

    def pipeline(unit: UnitBaseline, exclude_cluster: str) -> tuple[AuditReport, list[str]]:
        raw = saved[exclude_cluster]
        # Runs from before the shortlist existed have none; agent_shortlist is then skipped.
        return AuditReport.model_validate(raw["report"]), raw.get("shortlist", [])

    replayed: dict[str, dict[str, list[str]]] = {}
    if baselines_dir:
        rows = json.loads((baselines_dir / "results.json").read_text())["task1_rows"]
        for row in rows:
            if row["method"] in PAID_BASELINES:
                replayed.setdefault(row["method"], {})[row["cluster"]] = row["ranked"]
    clusters = sorted({record.cluster for record in records})
    return run_harness(records, clusters, units=units, pipeline=pipeline, k=k, replayed=replayed)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dprs", type=Path, required=True)
    parser.add_argument("--units", type=Path, help="UnitBaseline .jsonl, one typical unit per cluster")
    parser.add_argument("--out", type=Path, help="directory for results.json/.md and task CSVs")
    parser.add_argument("--k", type=int, default=3)
    # The agent calls a paid API, so it only runs when asked for.
    parser.add_argument("--live", action="store_true", help="also run the agent pipeline (paid API calls)")
    parser.add_argument(
        "--llm-baselines", action="store_true", help="also run the model-only baselines (paid, a few cents)"
    )
    parser.add_argument("--rescore", type=Path, help="re-score a run from its saved agent_reports/ (free)")
    parser.add_argument("--baselines", type=Path, help="with --rescore: replay LLM rows from")
    args = parser.parse_args()

    records = read_jsonl(args.dprs, DPRRecord)
    if args.rescore:
        result = rescore(args.rescore, records, args.baselines, args.k)
        print(to_markdown(result))
        if args.out:
            for path in write_report(result, args.out):
                print(f"wrote {path}")
        return
    units = {u.cluster: u for u in read_jsonl(args.units, UnitBaseline)} if args.units else None
    clusters = sorted({record.cluster for record in records})
    pipeline = _agent_pipeline(args.out / "agent_reports" if args.out else None) if args.live else None
    llm = None
    if args.llm_baselines:
        import os

        from agent.core import AGENT_MODEL
        from shared import ApiLLMClient

        # The same model as the agent, so the comparison is about the method, not the model.
        llm = ApiLLMClient(model=AGENT_MODEL, api_key=os.environ["OPENROUTER_API_KEY"])
    result = run_harness(records, clusters, units=units, pipeline=pipeline, llm=llm, k=args.k)
    print(to_markdown(result))
    if args.out:
        for path in write_report(result, args.out):
            print(f"wrote {path}")


if __name__ == "__main__":
    main()
