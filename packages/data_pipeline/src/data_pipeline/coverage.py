"""Builds the coverage table: what share of extracted DPRs needs each calculator
family. Drives which ~10 calculator families get built, per the scope table."""

from collections import Counter

from contracts import DPRRecord


def coverage_table(records: list[DPRRecord]) -> dict[str, float]:
    counts = Counter(record.technology for record in records)
    total = len(records)
    if total == 0:
        return {}
    return {name: count / total for name, count in counts.most_common()}
