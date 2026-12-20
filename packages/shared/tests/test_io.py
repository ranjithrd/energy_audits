from contracts import DPRRecord
from shared.io import read_jsonl, write_jsonl


def test_write_then_read_jsonl_round_trips(tmp_path):
    records = [
        DPRRecord(
            dpr_id="dpr-001",
            cluster="pali",
            technology="boiler",
            calculator_name="boiler_combustion",
            formula="savings = fuel_baseline * efficiency_gain",
            source_document="BEE_DPR_Pali_2019.pdf",
        )
    ]
    path = tmp_path / "records.jsonl"

    write_jsonl(path, records)
    loaded = read_jsonl(path, DPRRecord)

    assert loaded == records
