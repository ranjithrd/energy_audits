"""Builds a self-contained HTML page for a person to check a random sample of extracted values
against the PDFs, and scores the verdicts it exports. Each value links to the cited PDF page."""

import argparse
import html
import json
import random
from pathlib import Path

from data_pipeline.extraction.checks import relocate_citations
from data_pipeline.extraction.manual_checks import relocate_manual_citations
from data_pipeline.extraction.manual_schema import ManualExtraction
from data_pipeline.extraction.pdf_snippet import page_thumbnail, snippet
from data_pipeline.extraction.pdf_text import document_pages
from data_pipeline.extraction.schema import NUMERIC_FIELDS, Evidence, ExtractedDPR

DPR_SAMPLE = 8
MANUAL_SAMPLE = 2
MEASURES_PER_MANUAL = 5
INPUTS_PER_DPR = 4


def _item(doc: str, pdf: Path, field: str, ev: Evidence) -> dict:
    image = snippet(pdf, ev.page, ev.value, ev.quote) or page_thumbnail(pdf, ev.page)
    return {
        "doc": doc,
        "pdf": pdf.resolve().as_uri() + f"#page={ev.page}",
        "field": field,
        "value": ev.value,
        "unit": ev.unit,
        "page": ev.page,
        "quote": ev.quote,
        "image": image,
    }


def _dpr_items(record: ExtractedDPR, pdf: Path, rng: random.Random) -> list[dict]:
    doc = f"{pdf.parent.name} / {record.measure_title}"
    items = [_item(doc, pdf, name, getattr(record, name)) for name in NUMERIC_FIELDS if getattr(record, name)]
    params = rng.sample(record.parameters, min(INPUTS_PER_DPR, len(record.parameters)))
    return items + [_item(doc, pdf, f"input: {p.name}", p) for p in params]


def _manual_items(record: ManualExtraction, pdf: Path, rng: random.Random) -> list[dict]:
    quantified = [m for m in record.measures if m.annual_savings or m.investment]
    items = []
    for m in rng.sample(quantified, min(MEASURES_PER_MANUAL, len(quantified))):
        doc = f"{pdf.parent.name} manual / {m.title}"
        for name in ("annual_savings", "investment", "payback"):
            if getattr(m, name):
                items.append(_item(doc, pdf, name, getattr(m, name)))
    return items


def build_sample(
    dpr_cache: list[tuple[Path, Path]], manual_cache: list[tuple[Path, Path]], seed: int
) -> list[dict]:
    """Each pair is (cached extraction json, source pdf). Sampling is seeded so the page can be rebuilt."""
    rng = random.Random(seed)
    items = []
    for cache, pdf in rng.sample(dpr_cache, min(DPR_SAMPLE, len(dpr_cache))):
        record = ExtractedDPR.model_validate_json(cache.read_text())
        # The cache holds the model's own citations; the run corrects them only when checking.
        relocate_citations(record, document_pages(pdf))
        items += _dpr_items(record, pdf, rng)
    for cache, pdf in rng.sample(manual_cache, min(MANUAL_SAMPLE, len(manual_cache))):
        record = ManualExtraction.model_validate_json(cache.read_text())
        relocate_manual_citations(record, document_pages(pdf))
        items += _manual_items(record, pdf, rng)
    for i, item in enumerate(items):
        item["id"] = i
    return items


PAGE = (Path(__file__).with_name("review_page.html")).read_text()


def render(items: list[dict], seed: int) -> str:
    # Embedded JSON must not close the script tag early.
    payload = json.dumps(items).replace("</", "<\\/")
    return PAGE.replace("__ITEMS__", payload).replace("__SEED__", html.escape(str(seed)))


def score_verdicts(verdicts: list[dict]) -> dict:
    checked = [v for v in verdicts if v["verdict"] in ("ok", "wrong")]
    by_field: dict[str, list[int]] = {}
    for v in checked:
        group = "input" if v["field"].startswith("input:") else v["field"]
        by_field.setdefault(group, []).append(v["verdict"] == "ok")
    return {
        "checked": len(checked),
        "unsure": sum(v["verdict"] == "unsure" for v in verdicts),
        "unchecked": sum(v["verdict"] is None for v in verdicts),
        "accuracy": sum(v["verdict"] == "ok" for v in checked) / len(checked) if checked else None,
        "by_field": {k: sum(ok) / len(ok) for k, ok in sorted(by_field.items())},
        "wrong": [
            {k: v[k] for k in ("doc", "field", "value", "unit", "page", "note")}
            for v in checked
            if v["verdict"] == "wrong"
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    build = sub.add_parser("build")
    build.add_argument("--extraction-root", type=Path, required=True)
    build.add_argument("--data-root", type=Path, required=True, help="folder holding dprs/ and manuals/")
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--seed", type=int, default=20261107)
    score = sub.add_parser("score")
    score.add_argument("--verdicts", type=Path, required=True)
    args = parser.parse_args()

    if args.cmd == "score":
        print(json.dumps(score_verdicts(json.loads(args.verdicts.read_text())), indent=2))
        return
    dprs = []
    for cache in sorted(args.extraction_root.glob("full_*/*/*/*.json")):
        cluster = cache.parents[2].name.removeprefix("full_")
        pdf = args.data_root / "dprs" / cluster / f"{cache.stem}.pdf"
        if pdf.exists():
            dprs.append((cache, pdf))
    manuals = []
    for cache in sorted(args.extraction_root.glob("manuals_full/*/*/*.json")):
        found = sorted((args.data_root / "manuals" / cache.stem).glob("*.pdf"))
        if found:
            manuals.append((cache, found[0]))
    items = build_sample(dprs, manuals, args.seed)
    args.out.write_text(render(items, args.seed))
    print(f"{len(items)} values from {len(dprs)} DPRs and {len(manuals)} manuals sampled. {args.out}")


if __name__ == "__main__":
    main()
