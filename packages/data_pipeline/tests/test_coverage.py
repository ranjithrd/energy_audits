from contracts import DPRRecord
from data_pipeline.coverage import coverage_table


def _record(calculator_name: str) -> DPRRecord:
    return DPRRecord(
        dpr_id=f"dpr-{calculator_name}",
        cluster="pali",
        technology=calculator_name,
        calculator_name=calculator_name,
        formula="n/a",
        source_document="n/a",
    )


def test_coverage_table_is_fraction_of_total():
    records = [_record("boiler_combustion"), _record("boiler_combustion"), _record("efficient_motor")]

    table = coverage_table(records)

    assert table["boiler_combustion"] == 2 / 3
    assert table["efficient_motor"] == 1 / 3


def test_coverage_table_empty_input():
    assert coverage_table([]) == {}
