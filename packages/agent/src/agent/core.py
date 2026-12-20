"""The contract the App and Evaluation call: audit(unit, exclude_cluster) -> AuditReport.

The agent is the only component that talks to both retrieval.search and calculators.run. It is a
tool-calling loop (see DESIGN.md); the report is assembled here from the calculator runs the model
referenced, so it can never state a number that did not come back from a calculator.
"""

import json
import os
import re

from contracts import (
    AuditReport,
    CalcResult,
    CaseChunk,
    DPRRecord,
    ManualMeasure,
    Measure,
    PrecedentRange,
    SpotReading,
    UnitBaseline,
)
from shared import ApiLLMClient, LLMClient, assistant_message, get_logger

from agent.events import EventSink, step_event
from agent.prompt import system_prompt, unit_message
from agent.review import Reviewer
from agent.shortlist import rank_families
from agent.tools import Answerer, AuditState, Proposal, Toolset
from agent.web import OpenRouterSearch, WebResearcher

logger = get_logger(__name__)

AGENT_MODEL = os.environ.get("AGENT_MODEL", "anthropic/claude-haiku-5.5")
MAX_STEPS = 40
REVISION_STEPS = 12


def audit(
    unit: UnitBaseline,
    exclude_cluster: str | None = None,
    llm: LLMClient | None = None,
    researcher: WebResearcher | None = None,
    search=None,
    get_case=None,
    max_steps: int = MAX_STEPS,
    answerer: Answerer | None = None,
    reviewer: Reviewer | None = None,
    on_event: EventSink | None = None,
    interactive: bool = False,
    variant: str | None = None,
) -> AuditReport:
    return AuditRun(
        unit,
        exclude_cluster,
        llm,
        researcher,
        search,
        get_case,
        max_steps,
        answerer,
        reviewer,
        on_event,
        interactive,
        variant=variant,
    ).run()


class AuditRun:
    """One audit's conversation and state, kept so the web app can revise it after it finishes.
    interactive=True is the web app's mode (prompt addendum, tiered questions, equipment, withdraw,
    precedent ranges); the default is the evaluated agent, unchanged."""

    def __init__(
        self,
        unit: UnitBaseline,
        exclude_cluster: str | None = None,
        llm: LLMClient | None = None,
        researcher: WebResearcher | None = None,
        search=None,
        get_case=None,
        max_steps: int = MAX_STEPS,
        answerer: Answerer | None = None,
        reviewer: Reviewer | None = None,
        on_event: EventSink | None = None,
        interactive: bool = False,
        max_ask_rounds: int | None = None,
        variant: str | None = None,
    ) -> None:
        # Imported here so tests can inject an in-memory index without loading the on-disk one.
        import retrieval

        if llm is None:
            llm = ApiLLMClient(model=AGENT_MODEL, api_key=os.environ["OPENROUTER_API_KEY"])
            # A real audit gets web research and a review; a caller injecting its own model injects these too.
            researcher = researcher or WebResearcher(llm, OpenRouterSearch(llm))
            reviewer = reviewer or Reviewer(llm)
        self.llm, self.reviewer, self.on_event, self.max_steps = llm, reviewer, on_event, max_steps
        self.unit = unit
        # Web research is off in leave-one-cluster-out evaluation: it could find the held-out cluster's DPR.
        self.state = AuditState(exclude_cluster=exclude_cluster, web_enabled=exclude_cluster is None)
        self.tools = Toolset(
            self.state,
            search or retrieval.search,
            get_case or retrieval.get_case,
            researcher,
            unit,
            answerer,
            interactive,
            max_ask_rounds,
            variant,
        )
        self.messages: list[dict] = [
            {"role": "system", "content": system_prompt(interactive, variant)},
            {"role": "user", "content": unit_message(unit)},
        ]

    def run(self) -> AuditReport:
        state, tools, messages = self.state, self.tools, self.messages
        if not _loop(self.llm, messages, tools, self.max_steps, self.on_event):
            state.notes.append(f"Stopped after {self.max_steps} steps before the agent called finish.")
        elif self.reviewer is not None and (issues := self.reviewer.review(tools.unit, state)):
            # One review round: the agent fixes what was flagged under the same rules, then finishes again.
            state.reviewed_issues = issues
            state.finished = False
            messages.append(
                {
                    "role": "user",
                    "content": "A senior auditor reviewed your calculated measures and found these "
                    "problems:\n"
                    + "\n".join(f"- {i}" for i in issues)
                    + "\nFix each one: rerun the calculator and call propose_measure again with the same "
                    "title, "
                    "which replaces the old measure. If a point is wrong, say why with add_note. "
                    "Then call finish.",
                }
            )
            if not _loop(self.llm, messages, tools, REVISION_STEPS, self.on_event):
                state.notes.append("Stopped before finishing the reviewer's fixes.")
        return self.report()

    def revise(self, request: str, readings: list[SpotReading]) -> AuditReport:
        """The owner came back after the audit finished: to reject a measure, or with new data."""
        start = self.tools.add_readings(readings)
        self.tools.ask_rounds = 0  # a revision the owner asked for gets its own round of questions
        added = "".join(
            f"\n- unit:spot_readings[{start + i}].value = {r.value} {r.unit} ({r.parameter})"
            for i, r in enumerate(readings)
        )
        self.state.finished = False
        self.messages.append(
            {
                "role": "user",
                "content": f"The plant owner wrote: {request!r}"
                + (f"\nTheir new data, now in the unit:{added}" if readings else "")
                + "\nRevise the audit to match. Withdraw any measure they reject with withdraw_measure. "
                "Where data changed, rerun the affected calculators and propose again under the same "
                "title. Then call finish.",
            }
        )
        if not _loop(self.llm, self.messages, self.tools, REVISION_STEPS, self.on_event):
            self.state.notes.append("Stopped before finishing the revision.")
        return self.report()

    def report(self) -> AuditReport:
        get_case = self.tools._get_case if self.tools.interactive else None
        return _report(self.unit, self.state, get_case)

    def shortlist(self) -> list[str]:
        """Every measure family ranked for this unit, after the audit (see agent.shortlist)."""
        return rank_families(self.llm, self.messages, [m.technology for m in self.report().measures])


def _loop(
    llm: LLMClient, messages: list[dict], tools: Toolset, steps: int, on_event: EventSink | None = None
) -> bool:
    """Runs model turns until the agent calls finish (True) or the steps run out (False).
    on_event, when given, hears each tool step and each measure as it is accepted, for the live app."""
    nudged = False
    for _ in range(steps):
        turn = llm.chat(messages, tools.specs())
        messages.append(assistant_message(turn))
        if on_event and turn.content and turn.content.strip():
            on_event({"type": "message", "role": "agent", "text": turn.content.strip()})
        if not turn.tool_calls:
            # A reply with no tool call usually means the model thinks it is done; nudge once, then stop.
            if nudged:
                return True
            nudged = True
            messages.append({"role": "user", "content": "Use the tools; call finish when you are done."})
            continue
        for call in turn.tool_calls:
            result = tools.dispatch(call.name, call.arguments)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
            if on_event:
                _emit_step(on_event, call.name, call.arguments, result, tools)
        if tools.state.finished:
            return True
    return False


def _emit_step(on_event: EventSink, name: str, arguments: dict, result: str, tools: Toolset) -> None:
    parsed = json.loads(result)
    on_event(step_event(name, arguments, parsed))
    if name in ("propose_measure", "propose_indicative", "propose_stated_measure") and parsed.get("accepted"):
        # The last proposal is the one just accepted (a re-proposal is moved to the end).
        get_case = tools._get_case if tools.interactive else None
        measure = _measure(tools.state.proposals[-1], tools.state, get_case)
        on_event({"type": "measure", "measure": measure.model_dump()})
    if name == "withdraw_measure" and parsed.get("withdrawn"):
        on_event({"type": "withdrawn", "title": arguments["title"]})


def _report(unit: UnitBaseline, state: AuditState, get_case=None) -> AuditReport:
    measures = [_measure(p, state, get_case) for p in state.proposals]
    # Quantified measures by savings, then indicative ones in the order the agent found them.
    measures.sort(key=lambda m: (m.confidence == "indicative", -(m.annual_savings_value or 0)))
    review = [f"Reviewer flagged (the agent then revised): {i}" for i in state.reviewed_issues]
    return AuditReport(unit_name=unit.unit_name, measures=measures, notes=state.notes + review)


def _measure(proposal: Proposal, state: AuditState, get_case=None) -> Measure:
    """get_case is given in interactive mode only, to add what the cited precedents achieved."""
    extra = {"equipment": proposal.equipment}
    if get_case is not None:
        extra["precedent_range"] = precedent_range(proposal.cited_cases, get_case)
    if proposal.stated_savings is not None:
        # no_calculators ablation: the model's own figures, with no calculation behind them.
        return Measure(
            **extra,
            title=proposal.title,
            technology=proposal.family,
            description=proposal.description,
            annual_savings_value=proposal.stated_savings,
            annual_savings_unit="INR_per_year",
            investment=proposal.stated_investment,
            payback_years=proposal.stated_payback,
            cited_cases=[_cited(c, state) for c in proposal.cited_cases],
            confidence="estimated",
        )
    if proposal.calculation_run is None:
        return Measure(
            **extra,
            title=proposal.title,
            technology=proposal.family,
            description=proposal.description,
            cited_cases=[_cited(c, state) for c in proposal.cited_cases],
            missing_inputs=proposal.missing_inputs,
            confidence="indicative",
        )
    calculation, sources = state.runs[proposal.calculation_run]
    finance = state.runs[proposal.finance_run][0] if proposal.finance_run else None
    co2 = state.runs[proposal.co2_run][0] if proposal.co2_run else None
    return Measure(
        **extra,
        title=proposal.title,
        technology=proposal.family,
        calculator_name=calculation.calculator_name,
        description=proposal.description,
        annual_savings_value=calculation.outputs["annual_cost_savings"],
        annual_savings_unit="INR_per_year",
        investment=_input(finance, "investment"),
        payback_years=_output(finance, "payback_years"),
        irr=_output(finance, "irr"),
        co2_savings_tonnes_per_year=_output(co2, "co2_savings_tonnes_per_year"),
        cited_cases=[_cited(c, state) for c in proposal.cited_cases],
        calculation=calculation,
        finance=finance,
        input_sources=sources,
        missing_inputs=proposal.missing_inputs,
        confidence="estimated" if _borrows(proposal.calculation_run, state) else "calculated",
    )


RUN_REFERENCE = re.compile(r"run:(run\d+)")


def precedent_range(case_ids: list[str], get_case) -> PrecedentRange | None:
    """The span of savings and payback the cited DPRs and manual measures state, read from the records,
    so the figure shown for an indicative measure is the precedents' own, never the model's."""
    savings, payback = [], []
    for case_id in case_ids:
        record = None if case_id.startswith("web:") else get_case(case_id)
        if isinstance(record, DPRRecord):
            if record.annual_savings_value is not None and (
                record.annual_savings_unit or ""
            ).upper().startswith("INR"):
                savings.append(record.annual_savings_value)
            if record.payback_years is not None:
                payback.append(record.payback_years)
        elif isinstance(record, ManualMeasure):
            savings += [
                v for v in (record.annual_savings_inr, record.annual_savings_inr_max) if v is not None
            ]
            payback += [v for v in (record.payback_years, record.payback_years_max) if v is not None]
    if not savings and not payback:
        return None
    return PrecedentRange(
        cases=len(case_ids),
        annual_savings_min=min(savings, default=None),
        annual_savings_max=max(savings, default=None),
        payback_years_min=min(payback, default=None),
        payback_years_max=max(payback, default=None),
    )


def _borrows(run_id: str, state: AuditState) -> bool:
    """Whether a run, or any run it took a value from, used a figure borrowed from a precedent."""
    sources = state.runs[run_id][1].values()
    if any(s.startswith("case:") for s in sources):
        return True
    return any(_borrows(r, state) for s in sources for r in RUN_REFERENCE.findall(s) if r in state.runs)


def _cited(case_id: str, state: AuditState) -> CaseChunk:
    if case_id in state.seen_cases:
        return state.seen_cases[case_id]
    web = state.web_cases[case_id]
    return CaseChunk(
        chunk_id=web.id,
        text=f'{web.claim} "{web.quote}" ({web.reliability})',
        source_id=web.url,
        source_type="web",
        cluster="web",
        technology="",
        source_document=web.title,
    )


def _output(result: CalcResult | None, name: str) -> float | None:
    return result.outputs.get(name) if result else None


def _input(result: CalcResult | None, name: str) -> float | None:
    value = result.inputs.get(name) if result else None
    return float(value) if isinstance(value, int | float) else None
