"""Runs audits for the web app in background threads and turns the agent's questions into chat turns.

An audit runs either live (the real agent loop, or any AuditFn a test injects) or as a replay of a
stored sample report. Either way its events go to the session store, which the stream endpoint reads.
"""

import os
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from contracts import AuditReport, SpotReading, UnitBaseline
from shared import LLMClient, get_logger

from agent.core import AuditRun
from agent.events import AuditStopped, EventSink
from agent.intake import extract_baseline, read_answers
from agent.replay import Sample, replay
from agent.sessions import SessionStore
from agent.tools import Answerer

logger = get_logger(__name__)

ANSWER_TIMEOUT_S = 30 * 60
COST_CAP_USD = float(os.environ.get("AUDIT_COST_CAP_USD", "0.25"))


@dataclass
class Control:
    """What a running audit checks before each model call: whether the user pressed Stop, and spend."""

    cost_cap_usd: float = COST_CAP_USD
    cancelled: threading.Event = field(default_factory=threading.Event)


class GuardedLLM(LLMClient):
    """Wraps the audit's model client: refuses a call once the audit is stopped or over its spend cap.
    Other attributes (web_search, total_cost_usd) pass through to the wrapped client."""

    def __init__(self, llm: LLMClient, control: Control) -> None:
        self._llm = llm
        self._control = control

    def _check(self) -> None:
        if self._control.cancelled.is_set():
            raise AuditStopped("Stopped at your request.")
        spent = getattr(self._llm, "total_cost_usd", 0.0)
        if spent >= self._control.cost_cap_usd:
            raise AuditStopped(
                f"Stopped at the spend cap (${spent:.3f} of ${self._control.cost_cap_usd:.2f})."
            )

    def complete(self, prompt, **kwargs):
        self._check()
        return self._llm.complete(prompt, **kwargs)

    def chat(self, messages, tools):
        self._check()
        return self._llm.chat(messages, tools)

    def __getattr__(self, name):
        return getattr(self._llm, name)


# Builds the audit's run: the real agent in interactive mode, or a scripted one in tests.
AuditFn = Callable[[UnitBaseline, EventSink, Answerer, Control], AuditRun]
# "motor load: 75 %" or "hours = 6000 h/yr"; one reading per line or per semicolon.
READING = re.compile(r"^\s*(?P<parameter>[^:=]+?)\s*[:=]\s*(?P<value>-?[\d,]*\.?\d+)\s*(?P<unit>.*?)\s*$")


def parse_answer(text: str) -> list[SpotReading]:
    readings = []
    for part in re.split(r"[\n;]", text):
        if match := READING.match(part):
            value = float(match["value"].replace(",", ""))
            readings.append(SpotReading(parameter=match["parameter"], value=value, unit=match["unit"] or "-"))
    return readings


class Runner:
    def __init__(
        self,
        store: SessionStore,
        audit_fn: AuditFn | None = None,
        replay_delay: float = 0.6,
        reader: Callable[[], LLMClient] | None = None,
    ):
        self.store = store
        self.audit_fn = audit_fn  # None: the app runs in replay mode
        # Makes the model client that reads uploads and replies; None (replay mode) uses parse_answer.
        self.reader = reader
        self.replay_delay = replay_delay
        self._answers: dict[str, tuple[threading.Event, list[str]]] = {}
        self._controls: dict[str, Control] = {}
        # Finished live runs, kept in memory so the owner can revise them; a restart forgets them.
        self._runs: dict[str, tuple[AuditRun, Control]] = {}
        self._threads: dict[str, threading.Thread] = {}

    @property
    def live(self) -> bool:
        return self.audit_fn is not None

    def read_baseline(
        self, audit_id: str, name: str, sources: list[str], current: UnitBaseline | None
    ) -> None:
        """Reads the user's inputs into a draft baseline in the background, for them to confirm."""
        self.store.set_status(audit_id, "reading")

        def run() -> None:
            try:
                draft = extract_baseline(self.reader(), sources, name, current)
                self.store.append(audit_id, {"type": "baseline", "draft": True, **draft.model_dump()})
                self.store.set_status(audit_id, "confirming")
            except Exception as exc:  # whatever went wrong, the user can correct it and try again
                logger.exception("reading a baseline for %s failed", audit_id)
                text = f"I couldn't read that: {exc}. Try rephrasing, or attach a spreadsheet."
                self.store.append(audit_id, {"type": "message", "role": "agent", "text": text})
                self.store.set_status(audit_id, "confirming" if current else "new")

        threading.Thread(target=run, daemon=True).start()

    def start(
        self, audit_id: str, unit: UnitBaseline, sample: Sample | None = None, announce: bool = True
    ) -> None:
        if announce:
            self.store.append(audit_id, {"type": "baseline", "unit": unit.model_dump()})
        self.store.set_status(audit_id, "running")
        if self.live:
            control = Control()
            run = self.audit_fn(unit, self._sink(audit_id), self._answerer(audit_id), control)
            self._spawn(audit_id, run.run, control, keep=(run, control))
        else:
            control = Control()
            sink = self._sink(audit_id)
            self._spawn(audit_id, lambda: replay(sample, sink, self.replay_delay, control.cancelled), control)

    def wait(self, audit_id: str, timeout: float = 30) -> None:
        if thread := self._threads.get(audit_id):
            thread.join(timeout)

    def stop(self, audit_id: str) -> bool:
        control = self._controls.get(audit_id)
        if control is None:
            return False
        control.cancelled.set()
        if audit_id in self._answers:  # wake a run blocked on a question; its next model call stops it
            self._answers[audit_id][0].set()
        return True

    def can_revise(self, audit_id: str) -> bool:
        return audit_id in self._runs

    def revise(self, audit_id: str, text: str) -> None:
        run, control = self._runs[audit_id]
        self.store.set_status(audit_id, "running")

        def work() -> AuditReport:
            if self.reader is None:
                return run.revise(text, parse_answer(text))
            readings = read_answers(self.reader(), ["Any new or corrected data about the plant"], text)
            return run.revise(text, readings)

        self._spawn(audit_id, work, control, keep=(run, control))

    def running(self, audit_id: str) -> bool:
        return audit_id in self._controls

    def waiting(self, audit_id: str) -> bool:
        return audit_id in self._answers

    def answer(self, audit_id: str, text: str) -> None:
        done, slot = self._answers[audit_id]
        slot.append(text)
        done.set()

    def _sink(self, audit_id: str) -> EventSink:
        return lambda event: self.store.append(audit_id, event)

    def _spawn(
        self, audit_id: str, work: Callable[[], AuditReport], control: Control | None = None, keep=None
    ):
        """Runs work in a thread, then records its report and status; Stop and errors end it cleanly."""
        control = control or Control()
        sink = self._sink(audit_id)

        def body() -> None:
            try:
                report = work()
                sink({"type": "report", "report": report.model_dump()})
                self.store.set_status(audit_id, "done")
                if keep is not None:
                    self._runs[audit_id] = keep
            except AuditStopped as exc:
                sink(
                    {"type": "message", "role": "agent", "text": f"{exc} The measures found so far are kept."}
                )
                self.store.set_status(audit_id, "stopped")
                self._runs.pop(audit_id, None)
            except Exception as exc:  # the chat must say the run died, whatever killed it
                logger.exception("audit %s failed", audit_id)
                sink({"type": "message", "role": "agent", "text": f"The audit stopped with an error: {exc}"})
                self.store.set_status(audit_id, "error")
                self._runs.pop(audit_id, None)
            finally:
                self._answers.pop(audit_id, None)
                self._controls.pop(audit_id, None)

        thread = threading.Thread(target=body, daemon=True)
        self._threads[audit_id] = thread
        self._controls[audit_id] = control
        thread.start()

    def _answerer(self, audit_id: str) -> Answerer:
        def ask(questions: list) -> list[SpotReading]:
            # Interactive mode sends {question, tier, unlocks}; the plain agent sends strings.
            asked = [q if isinstance(q, dict) else {"question": q, "tier": "critical"} for q in questions]
            texts = [q["question"] for q in asked]
            done, slot = threading.Event(), []
            self._answers[audit_id] = (done, slot)
            self.store.append(audit_id, {"type": "question", "questions": texts, "asked": asked})
            self.store.set_status(audit_id, "waiting")
            answered = done.wait(ANSWER_TIMEOUT_S)
            self._answers.pop(audit_id, None)
            self.store.set_status(audit_id, "running")
            if not (answered and slot):
                return []
            if self.reader is None:
                return parse_answer(slot[0])
            try:
                return read_answers(self.reader(), texts, slot[0])
            except Exception:  # an unreadable model reply shouldn't kill the audit; fall back
                logger.exception("reading answers failed; falling back to the line parser")
                return parse_answer(slot[0])

        return ask
