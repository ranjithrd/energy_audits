"""Full records behind the search chunks, looked up by id. Search returns compact cards; the agent
asks for a whole case only when it needs the inputs and working."""

from functools import cache
from pathlib import Path

from contracts import DPRRecord, ManualMeasure
from shared import read_jsonl

HANDOVER = Path(__file__).resolve().parents[3] / "data_pipeline" / "data" / "handover"


@cache
def _cases(handover: Path = HANDOVER) -> dict[str, DPRRecord | ManualMeasure]:
    records: dict[str, DPRRecord | ManualMeasure] = {
        r.dpr_id: r for r in read_jsonl(handover / "dpr_records.jsonl", DPRRecord)
    }
    records.update({m.measure_id: m for m in read_jsonl(handover / "manual_measures.jsonl", ManualMeasure)})
    return records


def get_case(case_id: str, handover: Path = HANDOVER) -> DPRRecord | ManualMeasure | None:
    return _cases(handover).get(case_id)
