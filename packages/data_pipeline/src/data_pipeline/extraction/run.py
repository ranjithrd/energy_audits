"""Extract one cluster folder with Haiku, check, and write a review report.
Results are cached per model, so re-runs only pay for what is missing."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

if sys.platform != "win32":
    import fcntl
else:
    fcntl = None  # type: ignore[assignment]

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel
from shared import ApiLLMClient, get_logger

from data_pipeline.extraction.checks import (
    check_evidence,
    check_financials,
    check_headline,
    check_steps,
    relocate_citations,
)
from data_pipeline.extraction.extract import SYSTEM_PROMPT, extract_document, parse_model
from data_pipeline.extraction.pdf_text import pdf_pages, render_for_llm
from data_pipeline.extraction.schema import ExtractedDPR

logger = get_logger(__name__)
PRIMARY_MODEL = "anthropic/claude-haiku-5.5"


class BudgetExceeded(Exception):
    pass


def _load_spend(path: Path) -> float:
    return json.loads(path.read_text())["usd"] if path.exists() else 0.0


def _add_spend(path: Path, usd: float) -> None:
    # DPR and manual runs share one ledger and may overlap, so each adds its own cost to the current
    # total under a lock instead of writing back the total it read before a minutes-long request.
    with path.with_suffix(".lock").open("w") as lock:
        if fcntl is not None:
            fcntl.flock(lock, fcntl.LOCK_EX)
        path.write_text(json.dumps({"usd": _load_spend(path) + usd}))


def _extract_cached(client, pages, cache: Path, spend_path: Path, budget: float) -> ExtractedDPR:
    return extract_cached(
        client, render_for_llm(pages), cache, spend_path, budget, SYSTEM_PROMPT, ExtractedDPR
    )


def extract_cached[T: BaseModel](
    client, text: str, cache: Path, spend_path: Path, budget: float, system: str, model: type[T]
) -> T:
    if cache.exists():
        return model.model_validate_json(cache.read_text())
    raw_path = cache.with_suffix(".raw.txt")
    if raw_path.exists():
        # An earlier response that failed to parse may parse after a schema fix, at no cost.
        try:
            record = parse_model(raw_path.read_text(), model)
        except ValueError:
            pass
        else:
            cache.write_text(record.model_dump_json(indent=2))
            return record
    spent = _load_spend(spend_path)
    if spent >= budget:
        raise BudgetExceeded(f"spent ${spent:.4f} of ${budget:.2f}")
    before = client.total_cost_usd
    try:
        record = extract_document(client, text, raw_path, system, model)
    finally:
        _add_spend(spend_path, client.total_cost_usd - before)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(record.model_dump_json(indent=2))
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--budget-usd", type=float, default=2.0)
    parser.add_argument("--only", default="*", help="filename glob, for piloting single reports")
    args = parser.parse_args()

    load_dotenv()
    key = os.environ["OPENROUTER_API_KEY"]
    clients = {m: ApiLLMClient(model=m, api_key=key) for m in (PRIMARY_MODEL,)}
    args.out.mkdir(parents=True, exist_ok=True)
    spend_path = args.out.parent / "spend.json"

    rows = []
    # A prompt change must not silently reuse results from the old prompt.
    prompt_version = hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:8]
    for pdf in sorted(args.cluster_dir.glob(f"{args.only}.pdf")):
        pages = pdf_pages(pdf)
        records, flags = {}, []
        for model, client in clients.items():
            cache = args.out / prompt_version / model.replace("/", "__") / f"{pdf.stem}.json"
            try:
                records[model] = _extract_cached(client, pages, cache, spend_path, args.budget_usd)
            except (ValueError, httpx.HTTPError, KeyError) as exc:
                # One bad response must not stop a long run; nothing is cached, so a re-run retries it.
                flags.append(f"extract: {model}: extraction failed ({exc})")
            except BudgetExceeded as exc:
                logger.error("stopping: %s", exc)
                raise SystemExit(1) from exc
        primary = records.get(PRIMARY_MODEL)
        if primary:
            relocate_citations(primary, pages)
            flags += check_evidence(primary, pages) + check_headline(primary)
            flags += check_steps(primary) + check_financials(primary)
        rows.append({"file": pdf.name, "flags": flags})
        logger.info("%s: %d flags (spent $%.4f)", pdf.name, len(flags), _load_spend(spend_path))

    (args.out / "review.json").write_text(json.dumps(rows, indent=2))
    clean = sum(not r["flags"] for r in rows)
    print(f"{clean}/{len(rows)} clean. Spent ${_load_spend(spend_path):.4f}. {args.out / 'review.json'}")


if __name__ == "__main__":
    main()
