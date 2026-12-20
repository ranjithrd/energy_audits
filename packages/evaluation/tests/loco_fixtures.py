"""Shared 3-cluster fixture for the evaluation tests (uniquely named: tests have no __init__.py)."""

from contracts import DPRRecord, Equipment, UnitBaseline
from shared import LLMClient


def record(
    cluster: str, technology: str, savings: float, investment: float = 150_000, payback: float = 1.5
) -> DPRRecord:
    return DPRRecord(
        dpr_id=f"{cluster}-{technology}",
        cluster=cluster,
        technology=technology,
        calculator_name=f"{technology}_calc",
        calculator_inputs={"expert_savings": savings},
        formula="n/a",
        annual_savings_value=savings,
        annual_savings_unit="currency_per_year",
        investment=investment,
        payback_years=payback,
        source_document="test",
    )


def records() -> list[DPRRecord]:
    return [
        record("a", "efficient_motor", 100_000),
        record("a", "boiler_thermal", 200_000, investment=300_000, payback=1.5),
        record("b", "efficient_motor", 120_000),
        record("b", "boiler_thermal", 220_000, investment=300_000, payback=1.4),
        record("c", "efficient_motor", 110_000),
        record("c", "compressed_air", 50_000, investment=150_000, payback=3.0),
    ]


def unit(cluster: str, *types: str) -> UnitBaseline:
    return UnitBaseline(
        unit_name=f"unit {cluster}",
        sector="test",
        cluster=cluster,
        equipment=[Equipment(name=t, type=t) for t in types],
    )


def units() -> dict[str, UnitBaseline]:
    return {
        "a": unit("a", "efficient_motor", "boiler_thermal"),
        "b": unit("b", "Efficient_Motor", "boiler_thermal"),
        "c": unit("c", "efficient_motor", "compressor"),
    }


class FakeLLM(LLMClient):
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def complete(self, prompt: str, *, system: str | None = None, temperature: float = 0.0) -> str:
        self.prompts.append(prompt)
        return self.reply
