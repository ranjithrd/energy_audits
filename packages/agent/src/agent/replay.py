"""Replays a stored audit report as the steps that would have produced it, for demos without API spend.

Stored reports keep each measure's calculator runs and cited cases but not the agent's full tool log,
so the replay emits, per measure: the search that found its cases, a read of the first case, its
calculator and finance runs, then the proposal. Each step says it is a replay in its result.
"""

import json
import threading
import time
from pathlib import Path

from contracts import AuditReport, Measure, SpotReading, UnitBaseline
from pydantic import BaseModel

from agent.events import AuditStopped, EventSink, step_event
from agent.sessions import SessionStore

SAMPLES = Path(__file__).resolve().parents[4] / "sample_data" / "replays"
# Finished audits from the evaluation, one per mode, shown in the demo account's audit list.
DEMO_AUDITS = SAMPLES.parent / "demo_audits"


class Sample(BaseModel):
    slug: str
    label: str
    unit: UnitBaseline
    report: AuditReport
    # What the agent asked and the figures it got back, for an audit run with someone answering.
    questions: list[str] = []
    answers: list[SpotReading] = []
    # A recorded run's own events (agent messages, every tool step, questions); replayed as they happened.
    events: list[dict] = []


def load_samples(root: Path = SAMPLES) -> dict[str, Sample]:
    samples = {}
    for path in sorted(root.glob("*.json")):
        samples[path.stem] = Sample.model_validate({**json.loads(path.read_text()), "slug": path.stem})
    return samples


def replay(
    sample: Sample, on_event: EventSink, delay: float = 0.6, cancelled: threading.Event | None = None
) -> AuditReport:
    """Stops early, with the measures so far, when cancelled is set (the app's Stop button)."""
    report = sample.report
    if sample.questions:
        asked = [{"question": q, "tier": "critical"} for q in sample.questions]
        on_event({"type": "question", "questions": sample.questions, "asked": asked})
        time.sleep(delay)
        on_event({"type": "message", "role": "user", "text": _answer_text(sample.answers)})
    runs = 0
    for measure in report.measures:
        steps = _measure_steps(measure, runs)
        runs += sum(1 for s in steps if s["tool"] == "run_calculator")
        for step in steps:
            time.sleep(delay)
            if cancelled and cancelled.is_set():
                raise AuditStopped("Stopped at your request.")
            on_event(step)
        on_event({"type": "measure", "measure": measure.model_dump()})
    for note in report.notes:
        time.sleep(delay)
        on_event(step_event("add_note", {"text": note}, {"accepted": True}))
    on_event(step_event("finish", {}, {"finished": True}))
    return report


def _answer_text(answers: list[SpotReading]) -> str:
    if not answers:
        return "I don't have those figures."
    return "\n".join(f"{a.parameter.replace('_', ' ')}: {a.value:g} {a.unit}" for a in answers)


def seed_demo_audits(store: SessionStore, owner: str, root: Path = DEMO_AUDITS) -> None:
    """Puts each stored demo audit in the owner's list as a finished audit, replacing an earlier copy so
    a re-recorded demo shows up on the next start."""
    demos = load_samples(root)
    labels = {s.label for s in demos.values()}
    for old in store.list_for(owner):
        if old.name in labels:
            store.delete(old.id)
    for sample in demos.values():
        audit_id = store.create(sample.label, owner).id
        store.append(audit_id, {"type": "baseline", "unit": sample.unit.model_dump()})
        report = sample.report
        if sample.events:
            for event in sample.events:
                store.append(audit_id, event)
        else:
            replay(sample, lambda event, a=audit_id: store.append(a, event), delay=0)
        store.append(audit_id, {"type": "report", "report": report.model_dump()})
        store.set_status(audit_id, "done")


def _measure_steps(measure: Measure, runs: int) -> list[dict]:
    steps = []
    if measure.cited_cases:
        cards = [{"case_id": c.source_id, "type": c.source_type, "card": c.text} for c in measure.cited_cases]
        steps.append(
            step_event(
                "search_cases",
                {"query": measure.title, "family": measure.technology},
                {"cases": cards, "replayed": True},
            )
        )
        first = measure.cited_cases[0]
        steps.append(step_event("get_case", {"case_id": first.source_id}, {**cards[0], "replayed": True}))
    calc_run = None
    for calc in filter(None, (measure.calculation, measure.finance)):
        runs += 1
        run_id = f"run{runs}"
        calc_run = calc_run or run_id
        sources = measure.input_sources if calc is measure.calculation else {}
        steps.append(
            step_event(
                "run_calculator",
                {"name": calc.calculator_name, "inputs": calc.inputs, "input_sources": sources},
                {"run_id": run_id, "outputs": calc.outputs, "trace": calc.trace},
            )
        )
    tool = "propose_measure" if measure.calculation else "propose_indicative"
    arguments = {"title": measure.title, "family": measure.technology, "description": measure.description}
    if calc_run:
        arguments["calculation_run"] = calc_run
    steps.append(step_event(tool, arguments, {"accepted": True}))
    return steps
