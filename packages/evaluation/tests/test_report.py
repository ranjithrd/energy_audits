from pathlib import Path

from contracts import DPRRecord, UnitBaseline
from evaluation.harness import HarnessResult, run_harness
from evaluation.report import to_markdown, write_report
from loco_fixtures import records
from shared import read_jsonl

ROOT = Path(__file__).resolve().parents[3]


def test_write_report_creates_all_files(tmp_path):
    result = run_harness(records(), ["a", "b", "c"])
    result.task3 = {"most_popular": {"recall@3": 0.5}}
    paths = write_report(result, tmp_path)
    assert {p.name for p in paths} == {"results.json", "results.md", "task1.csv", "task2.csv", "task3.csv"}
    assert all(p.exists() for p in paths)
    markdown = (tmp_path / "results.md").read_text()
    assert "## Task 1" in markdown and "| most_popular |" in markdown


def test_empty_task_says_so():
    assert "_No method could run yet._" in to_markdown(HarnessResult())


def test_harness_on_repo_sample_data_fills_every_table():
    dprs = read_jsonl(ROOT / "sample_data" / "dprs" / "sample_dprs.jsonl", DPRRecord)
    units = {
        u.cluster: u for u in read_jsonl(ROOT / "sample_data" / "units" / "sample_units.jsonl", UnitBaseline)
    }
    assert set(units) == {r.cluster for r in dprs}
    result = run_harness(dprs, sorted(units), units=units)
    assert result.task1 and result.task2 and result.task3
