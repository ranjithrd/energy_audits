"""Builds the component handover from the cached extractions: dpr_records.jsonl,
manual_measures.jsonl and the coverage table. Every check is re-run here rather than read from
old review files, so the flags always match the current check code. Costs nothing: no LLM calls."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from contracts import FAMILY_CALCULATOR, UNCLASSIFIED
from shared import get_logger, write_jsonl

from data_pipeline.extraction import calc_inputs
from data_pipeline.extraction.checks import (
    check_evidence,
    check_financials,
    check_headline,
    check_steps,
    relocate_citations,
)
from data_pipeline.extraction.convert import to_dpr_record, to_manual_measures
from data_pipeline.extraction.extract import SYSTEM_PROMPT
from data_pipeline.extraction.manual_checks import check_manual, relocate_manual_citations
from data_pipeline.extraction.manual_extract import MANUAL_PROMPT
from data_pipeline.extraction.manual_schema import ManualExtraction
from data_pipeline.extraction.pdf_text import document_pages, has_text_layer, pdf_pages
from data_pipeline.extraction.run import PRIMARY_MODEL
from data_pipeline.extraction.schema import ExtractedDPR
from data_pipeline.families import tag_family

logger = get_logger(__name__)


def _version(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()[:8]


def build_dprs(extraction_root: Path, dpr_root: Path) -> tuple[list, list[str]]:
    records, missing = [], []
    model_dir = PRIMARY_MODEL.replace("/", "__")
    for pdf in sorted(dpr_root.glob("*/*.pdf")):
        cluster = pdf.parent.name
        cache = extraction_root / f"full_{cluster}" / _version(SYSTEM_PROMPT) / model_dir / f"{pdf.stem}.json"
        if not cache.exists():
            missing.append(f"{cluster}/{pdf.name}")
            continue
        record = ExtractedDPR.model_validate_json(cache.read_text())
        pages = pdf_pages(pdf)
        relocate_citations(record, pages)
        flags = check_evidence(record, pages) + check_headline(record) + check_steps(record)
        flags += check_financials(record)
        family = tag_family(
            record.technology, record.measure_title, record.existing_system, record.proposed_system
        )
        records.append(to_dpr_record(record, pdf, cluster, family, flags))
    return records, missing


# Manual folders spell some clusters differently from the DPR folders. Leave-one-cluster-out must hide
# a cluster's manual along with its DPRs, so both share the DPR folder's name.
MANUAL_CLUSTER_ALIASES = {"odisha": "orissa"}


def dpr_cluster_name(manual_cluster: str, dpr_clusters: list[str]) -> str:
    first = manual_cluster.split("_")[0].lower()
    first = MANUAL_CLUSTER_ALIASES.get(first, first)
    matches = [c for c in dpr_clusters if c.split("_")[0].lower() == first]
    return matches[0] if len(matches) == 1 else manual_cluster


def build_manuals(
    extraction_root: Path, manual_root: Path, dpr_clusters: list[str]
) -> tuple[list, list[str]]:
    measures, missing = [], []
    model_dir = PRIMARY_MODEL.replace("/", "__")
    for cache_dir in sorted(
        (extraction_root / "manuals_full" / _version(MANUAL_PROMPT) / model_dir).glob("*.json")
    ):
        found = sorted((manual_root / cache_dir.stem).glob("*.pdf"))
        if not found:
            missing.append(cache_dir.stem)
            continue
        pdf = found[0]
        record = ManualExtraction.model_validate_json(cache_dir.read_text())
        pages = document_pages(pdf)
        relocate_manual_citations(record, pages)
        flags = check_manual(record, pages)
        if not has_text_layer(pdf_pages(pdf)):
            # The checks compare values with the OCR text itself, so they cannot catch an OCR misread.
            flags.append("note: extracted from OCR; check every figure against the scanned page")
        families = [
            tag_family(m.technology, m.title, m.existing_system, m.proposed_system) for m in record.measures
        ]
        cluster = dpr_cluster_name(cache_dir.stem, dpr_clusters)
        measures += to_manual_measures(record, pdf, cluster, families, flags)
    return measures, missing


def coverage(dprs: list, measures: list) -> dict:
    dpr_counts = Counter(r.technology for r in dprs)
    manual_counts = Counter(m.technology for m in measures)
    quantified = Counter(m.technology for m in measures if m.annual_savings_inr)
    clusters: dict[str, set[str]] = {}
    for r in dprs:
        clusters.setdefault(r.technology, set()).add(r.cluster)
    for m in measures:
        clusters.setdefault(m.technology, set()).add(m.cluster)
    families = sorted(clusters, key=lambda f: -(dpr_counts[f] * 3 + manual_counts[f]))
    return {
        "dpr_total": len(dprs),
        "manual_measure_total": len(measures),
        "families": [
            {
                "family": f,
                "calculator": FAMILY_CALCULATOR.get(f, UNCLASSIFIED),
                "dprs": dpr_counts[f],
                "dpr_share": round(dpr_counts[f] / len(dprs), 4) if dprs else 0,
                "manual_measures": manual_counts[f],
                "manual_measures_quantified": quantified[f],
                "clusters": len(clusters[f]),
                "cluster_names": sorted(clusters[f]),
            }
            for f in families
        ],
    }


def coverage_markdown(table: dict) -> str:
    lines = [
        "# Calculator coverage\n",
        f"{table['dpr_total']} DPRs, {table['manual_measure_total']} manual measures.\n",
        "| Family | Calculator | DPRs | DPR share | Manual measures (quantified) | Clusters |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in table["families"]:
        lines.append(
            f"| {row['family']} | {row['calculator']} | {row['dprs']} | {row['dpr_share']:.1%} | "
            f"{row['manual_measures']} ({row['manual_measures_quantified']}) | {row['clusters']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extraction-root", type=Path, required=True)
    parser.add_argument("--data-root", type=Path, required=True, help="folder holding dprs/ and manuals/")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    dprs, missing_dprs = build_dprs(args.extraction_root, args.data_root / "dprs")
    calc_inputs.attach(dprs, args.extraction_root)
    dpr_clusters = sorted(p.name for p in (args.data_root / "dprs").iterdir() if p.is_dir())
    measures, missing_manuals = build_manuals(args.extraction_root, args.data_root / "manuals", dpr_clusters)
    args.out.mkdir(parents=True, exist_ok=True)
    write_jsonl(args.out / "dpr_records.jsonl", dprs)
    write_jsonl(args.out / "manual_measures.jsonl", measures)
    table = coverage(dprs, measures)
    (args.out / "coverage.json").write_text(json.dumps(table, indent=2))
    (args.out / "coverage.md").write_text(coverage_markdown(table))
    if missing_dprs:
        logger.warning("%d DPRs have no extraction yet: %s", len(missing_dprs), missing_dprs[:10])
    print(
        f"{len(dprs)} DPR records, {len(measures)} manual measures, {len(table['families'])} families. "
        f"{len(missing_dprs)} DPRs and {len(missing_manuals)} manuals missing. {args.out}"
    )


if __name__ == "__main__":
    main()
