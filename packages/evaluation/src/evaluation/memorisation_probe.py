"""Checks whether a model is reciting a memorised DPR instead of reasoning from the
retrieved case: perturb a retrieved case's numbers and confirm the output changes."""

import re

from contracts import CaseChunk, DPRRecord, Measure

# Comma-grouped numbers (incl. Indian 1,38,000) or plain ones. Digits right after a letter are part of a
# name (CO2, O2, IE3) and stay; a unit right after the number ("45kW", "3600hrs") doesn't stop scaling.
_NUMBER = re.compile(r"(?<![A-Za-z\d.,_])(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?")
_YEAR = re.compile(r"(?:19|20)\d\d")
_PROBED_FIELDS = ("annual_savings_value", "investment", "payback_years")


def _scale(match: re.Match, scale: float) -> str:
    text = match.group(0)
    if _YEAR.fullmatch(text):
        return text
    value = float(text.replace(",", "")) * scale
    return str(round(value)) if value >= 100 else f"{value:.3g}"


def perturb_case(chunk: CaseChunk, scale: float = 1.2) -> CaseChunk:
    return chunk.model_copy(
        update={
            "text": _NUMBER.sub(lambda m: _scale(m, scale), chunk.text),
            "chunk_id": f"{chunk.chunk_id}-x{scale:g}",
        }
    )


def probe_sensitivity(original_output: DPRRecord | Measure, perturbed_output: DPRRecord | Measure) -> bool:
    """True if the output changed in response to the perturbed input (i.e. not memorised)."""
    for field in _PROBED_FIELDS:
        before, after = getattr(original_output, field), getattr(perturbed_output, field)
        if (before is None) != (after is None):
            return True
        if before is not None and abs(after - before) > 0.01 * abs(before):
            return True
    return False
