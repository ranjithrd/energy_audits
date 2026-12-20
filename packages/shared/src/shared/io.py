"""Generic JSONL read/write for any contracts model. Every component should load/save
its *.jsonl files through these two functions instead of hand-rolling json.loads loops."""

from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

ModelT = TypeVar("ModelT", bound=BaseModel)


def read_jsonl(path: Path | str, model: type[ModelT]) -> list[ModelT]:
    lines = Path(path).read_text().splitlines()
    return [model.model_validate_json(line) for line in lines if line.strip()]


def write_jsonl(path: Path | str, records: list[BaseModel]) -> None:
    text = "\n".join(record.model_dump_json() for record in records)
    Path(path).write_text(text + "\n" if text else "")
