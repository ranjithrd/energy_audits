"""CaseChunk: a retrieved, citable piece of a DPR or manual (Retrieval -> Agent)."""

from pydantic import BaseModel, Field


class CaseChunk(BaseModel):
    chunk_id: str
    text: str
    source_id: str
    source_type: str  # "dpr" | "manual"
    cluster: str
    technology: str
    score: float | None = None
    calculator_name: str | None = None
    source_document: str | None = None
    source_pages: list[int] = Field(default_factory=list)
