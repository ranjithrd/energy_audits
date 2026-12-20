"""Leave-one-cluster-out search over the real handover data (BM25 only, so no embedding model is needed
in CI), per the plan's "Done when" for component 3."""

from functools import cache

from contracts import DPRRecord, ManualMeasure
from retrieval import Index
from retrieval.cases import HANDOVER
from retrieval.chunking import chunk_dpr, chunk_manual
from shared import read_jsonl


@cache
def _index() -> Index:
    chunks = [c for r in read_jsonl(HANDOVER / "dpr_records.jsonl", DPRRecord) for c in chunk_dpr(r)]
    chunks += [
        c for m in read_jsonl(HANDOVER / "manual_measures.jsonl", ManualMeasure) for c in chunk_manual(m)
    ]
    return Index.build(chunks, embed=False)


def test_pali_boiler_query_excludes_pali_cluster():
    results = _index().search("boiler efficiency improvement", exclude_cluster="pali-textile-cluster")
    assert results
    assert all(c.cluster != "pali-textile-cluster" for c in results)
    assert any(c.technology == "boiler_thermal" for c in results)


def test_family_filter_returns_only_that_family():
    results = _index().search("replace old motor", family="efficient_motor", top_k=10)
    assert results and all(c.technology == "efficient_motor" for c in results)


def test_unit_sector_lifts_same_industry_cases():
    query, held_out = "boiler fuel saving", "warangal-rice-mills-cluster"
    plain = _index().search(query, exclude_cluster=held_out, family="boiler_thermal", top_k=5)
    preferred = _index().search(
        query, exclude_cluster=held_out, family="boiler_thermal", top_k=5, prefer="rice"
    )
    assert sum("rice" in c.cluster for c in preferred) > sum("rice" in c.cluster for c in plain)
