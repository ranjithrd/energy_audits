from contracts import DPRRecord
from evaluation.metrics import savings_percent_error, technology_match_rate


def _record(technology: str, savings: float | None) -> DPRRecord:
    return DPRRecord(
        dpr_id="x",
        cluster="pali",
        technology=technology,
        calculator_name=technology,
        formula="n/a",
        source_document="n/a",
        annual_savings_value=savings,
    )


def test_savings_percent_error():
    predicted = _record("boiler_thermal", 110.0)
    actual = _record("boiler_thermal", 100.0)
    assert savings_percent_error(predicted, actual) == 0.1


def test_savings_percent_error_none_when_actual_missing():
    predicted = _record("boiler_thermal", 110.0)
    actual = _record("boiler_thermal", None)
    assert savings_percent_error(predicted, actual) is None


def test_technology_match_rate():
    predictions = [_record("boiler_thermal", None), _record("efficient_motor", None)]
    actuals = [_record("boiler_thermal", None), _record("pump", None)]
    assert technology_match_rate(predictions, actuals) == 0.5
