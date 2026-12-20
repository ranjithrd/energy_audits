"""Extracts DPRRecord rows from BEE DPR / cluster manual PDFs using an LLM, plus a
verification question per record for the hand-check pass."""

from pathlib import Path

from contracts import DPRRecord
from shared import get_logger

logger = get_logger(__name__)


class VerificationQuestion:
    """A yes/no question a human reviewer answers to confirm one extracted DPRRecord,
    e.g. 'Does the DPR state an investment of ₹X for this measure?'"""

    def __init__(self, dpr_id: str, question: str) -> None:
        self.dpr_id = dpr_id
        self.question = question


def extract_dpr_records(pdf_path: Path, cluster: str) -> tuple[list[DPRRecord], list[VerificationQuestion]]:
    raise NotImplementedError(
        "LLM extraction pipeline: chunk PDF, prompt for DPRRecord fields, "
        "generate a verification question per record"
    )


def tag_calculator_family(record: DPRRecord) -> str:
    """Maps a DPRRecord's technology/formula to the calculators package's registry name."""
    raise NotImplementedError("match record.technology against calculators.list_specs()")
