"""Builds the search index from the data pipeline's handover files. No API calls; the embedding model
runs locally and is downloaded once by fastembed."""

import argparse
from pathlib import Path

from contracts import DPRRecord, ManualMeasure
from shared import read_jsonl

from retrieval.cases import HANDOVER
from retrieval.chunking import chunk_dpr, chunk_manual
from retrieval.search import DEFAULT_INDEX, build_index


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handover", type=Path, default=HANDOVER)
    parser.add_argument("--out", type=Path, default=DEFAULT_INDEX)
    args = parser.parse_args()
    chunks = [c for r in read_jsonl(args.handover / "dpr_records.jsonl", DPRRecord) for c in chunk_dpr(r)]
    chunks += [
        c for m in read_jsonl(args.handover / "manual_measures.jsonl", ManualMeasure) for c in chunk_manual(m)
    ]
    build_index(chunks, args.out)
    print(f"{len(chunks)} chunks indexed. {args.out}")


if __name__ == "__main__":
    main()
