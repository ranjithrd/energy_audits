"""Parses RVCE's own energy bills and equipment list into the UnitBaseline schema."""

from pathlib import Path

from contracts import UnitBaseline


def parse_rvce_unit(bills_path: Path, equipment_path: Path) -> UnitBaseline:
    raise NotImplementedError("parse RVCE's bill PDFs/sheets and equipment list into UnitBaseline")
