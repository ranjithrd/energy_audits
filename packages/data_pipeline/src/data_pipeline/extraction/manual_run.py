"""Extract BEE-SME cluster manuals with Haiku, check, and write a review report. Shares the DPR
run's spend ledger when --out sits beside the DPR outputs, so one cap covers both."""

import argparse
import hashlib
import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from shared import ApiLLMClient, get_logger

from data_pipeline.extraction.manual_checks import check_manual, relocate_manual_citations
from data_pipeline.extraction.manual_extract import MANUAL_PROMPT
from data_pipeline.extraction.manual_schema import ManualExtraction
from data_pipeline.extraction.pdf_text import (
    has_text_layer,
    is_manual_content,
    ocr_pages,
    pdf_pages,
    render_for_llm,
)
from data_pipeline.extraction.run import PRIMARY_MODEL, BudgetExceeded, _load_spend, extract_cached

logger = get_logger(__name__)
# Full manuals run 73-169 pages; cluster profiles are 17-54 pages and rarely quantify measures.
FULL_MANUAL_MIN_PAGES = 70
# A whole manual is one request with a long answer, well past the client's default timeout.
TIMEOUT_SECONDS = 900.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manuals-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--budget-usd", type=float, required=True)
    parser.add_argument("--only", default="*", help="filename glob, for piloting single manuals")
    args = parser.parse_args()

    load_dotenv()
    client = ApiLLMClient(
        model=PRIMARY_MODEL, api_key=os.environ["OPENROUTER_API_KEY"], timeout=TIMEOUT_SECONDS
    )
    args.out.mkdir(parents=True, exist_ok=True)
    spend_path = args.out.parent / "spend.json"
    prompt_version = hashlib.sha256(MANUAL_PROMPT.encode()).hexdigest()[:8]

    rows = []
    for pdf in sorted(args.manuals_dir.glob(f"*/{args.only}.pdf")):
        pages = pdf_pages(pdf)
        if len(pages) < FULL_MANUAL_MIN_PAGES:
            continue
        flags = []
        if not has_text_layer(pages):
            pages = ocr_pages(pdf)
            flags.append("note: no text layer, extracted from OCR")
        cache = args.out / prompt_version / PRIMARY_MODEL.replace("/", "__") / f"{pdf.parent.name}.json"
        text = render_for_llm(pages, keep=is_manual_content)
        try:
            record = extract_cached(
                client, text, cache, spend_path, args.budget_usd, MANUAL_PROMPT, ManualExtraction
            )
        except (ValueError, httpx.HTTPError, KeyError) as exc:
            flags.append(f"extract: extraction failed ({exc})")
            record = None
        except BudgetExceeded as exc:
            logger.error("stopping: %s", exc)
            raise SystemExit(1) from exc
        if record:
            relocate_manual_citations(record, pages)
            flags += check_manual(record, pages)
        rows.append(
            {
                "file": str(pdf.relative_to(args.manuals_dir)),
                "measures": len(record.measures) if record else 0,
                "flags": flags,
            }
        )
        logger.info(
            "%s: %d measures, %d flags (spent $%.4f)",
            pdf.parent.name,
            rows[-1]["measures"],
            len(flags),
            _load_spend(spend_path),
        )

    (args.out / "review.json").write_text(json.dumps(rows, indent=2))
    print(f"{len(rows)} manuals. Spent ${_load_spend(spend_path):.4f}. {args.out / 'review.json'}")


if __name__ == "__main__":
    main()
