"""The tools the agent model can call, and the audit state they guard.

The rules the report depends on are enforced here, not left to the prompt:
- a calculator input must say where it came from, and a case it borrows from must have been retrieved;
- a proposed measure points at calculator runs by id, so its numbers are copied from CalcResults;
- the held-out cluster is excluded inside search, so leave-one-cluster-out cannot leak.
"""

import inspect
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import calculators
from contracts import FAMILIES, CalcResult, CaseChunk, DPRRecord, ManualMeasure, SpotReading, UnitBaseline
from pydantic import BaseModel

from agent import variants
from agent.sources import CONSTANTS, SourceError, SourceResolver
from agent.web import WebCase, WebResearcher

SearchFn = Callable[..., list[CaseChunk]]
CaseFn = Callable[[str], DPRRecord | ManualMeasure | None]

SEARCH_TOP_K = 5
CASE_INPUTS_SHOWN = 6


@dataclass
class Proposal:
    title: str
    family: str
    description: str
    calculation_run: str | None  # None for an indicative measure
    finance_run: str | None
    co2_run: str | None
    cited_cases: list[str]
    missing_inputs: list[str]
    equipment: str | None = None  # interactive mode only: what the measure acts on
    # no_calculators ablation only: the figures the model stated, in place of calculator runs.
    stated_savings: float | None = None
    stated_investment: float | None = None
    stated_payback: float | None = None


@dataclass
class AuditState:
    exclude_cluster: str | None
    web_enabled: bool
    seen_cases: dict[str, CaseChunk] = field(default_factory=dict)
    web_cases: dict[str, WebCase] = field(default_factory=dict)
    runs: dict[str, tuple[CalcResult, dict[str, str]]] = field(default_factory=dict)
    proposals: list[Proposal] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    reviewed_issues: list[str] = field(default_factory=list)
    finished: bool = False


# Answers the agent's questions with data about the unit: the user in the app, a simulated auditor in
# evaluation. It returns only facts it actually has; an empty list means it has none. In interactive mode
# each question is a dict (question, tier, unlocks) rather than a string.
Answerer = Callable[[list], list[SpotReading]]


def _function(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


STRING = {"type": "string"}
STRINGS = {"type": "array", "items": STRING}

TOOL_SPECS = [
    _function(
        "search_cases",
        "Search 277 BEE detailed project reports and 380 cluster-manual measures for precedents. Returns "
        "compact cards. Filter by measure family when you know it.",
        {"query": STRING, "family": {"type": "string", "enum": FAMILIES}},
        ["query"],
    ),
    _function(
        "get_case",
        "Full record of one case found by search: inputs with pages, working, flags.",
        {
            "case_id": STRING,
        },
        ["case_id"],
    ),
    _function("list_calculators", "Every calculator with its purpose and required inputs.", {}, []),
    _function("get_calculator_schema", "Full input schema of one calculator.", {"name": STRING}, ["name"]),
    _function(
        "run_calculator",
        "Run a calculator. input_sources gives every input's origin, and code fills or checks the value: "
        "'unit:<path>' reads the audited unit (e.g. unit:equipment[2].nameplate_kw); 'run:<run id>.<output>' "
        "takes an earlier run's output; 'derived:<formula>' computes from {unit:...} and {run:...} "
        "placeholders, e.g. derived:{unit:spot_readings[3].value} / {unit:equipment[0].nameplate_kw} * 100; "
        "'case:<case id>' borrows a number that case states (DPR, manual or web); "
        f"'constant:<name>' is one of {sorted(CONSTANTS)} (or any label for a text input). "
        "Code fills unit, run, derived and constant "
        "values, so any number works as the input value for those. Bare numbers in a derived formula must be "
        "unit conversions (100, 1000, 100000, 860, 0.746, ...).",
        {"name": STRING, "inputs": {"type": "object"}, "input_sources": {"type": "object"}},
        ["name", "inputs", "input_sources"],
    ),
    _function(
        "research_web",
        "Ask a research agent to search the web for figures this corpus lacks (equipment outside the SME "
        "clusters, current prices). Returns citable web cases with ids like web:1.",
        {"question": STRING},
        ["question"],
    ),
    _function(
        "propose_measure",
        "Add a measure to the report. Its figures are taken from the calculator runs you reference, never "
        "from text. calculation_run is the run giving annual_cost_savings; finance_run and co2_run are "
        "optional.",
        {
            "title": STRING,
            "family": {"type": "string", "enum": FAMILIES},
            "description": STRING,
            "calculation_run": STRING,
            "finance_run": STRING,
            "co2_run": STRING,
            "cited_cases": STRINGS,
            "missing_inputs": STRINGS,
        },
        ["title", "family", "description", "calculation_run", "cited_cases"],
    ),
    _function(
        "propose_indicative",
        "Add a measure you are confident applies but cannot quantify, because the unit lacks the data or no "
        "calculator fits. It carries no figures. Cite the precedents that support it, and list in "
        "data_needed "
        "exactly what data would let it be calculated.",
        {
            "title": STRING,
            "family": {"type": "string", "enum": FAMILIES},
            "description": STRING,
            "cited_cases": STRINGS,
            "data_needed": STRINGS,
        },
        ["title", "family", "description", "cited_cases", "data_needed"],
    ),
    _function(
        "ask_user",
        "Ask the auditor for data the unit lacks. Ask only for what decides whether a measure can be "
        "calculated (hours, loads, consumption, efficiencies, counts), most valuable first, a few questions "
        "at a time. Any data they have is added to the unit as spot readings you can cite with unit: paths.",
        {"questions": STRINGS},
        ["questions"],
    ),
    _function(
        "add_note",
        "Record a remark that is not a measure (data quality, a conflict in readings). "
        "Notes carry no numbers.",
        {"text": STRING, "cited_cases": STRINGS},
        ["text"],
    ),
    _function("finish", "End the audit once every opportunity is proposed or noted.", {}, []),
]


# Interactive mode (the web app) changes three tools and adds one. Evaluation never sees these, so its
# results stay reproducible from the default specs above.
INTERACTIVE_SPECS = {
    "ask_user": _function(
        "ask_user",
        "Ask the plant owner, once, for every figure the unit lacks across all the measures you plan. "
        "You get one call: put everything in it (at most 8 questions). Rank them by how much "
        "saving each answer would let you quantify, largest first. tier is 'critical' when no measure can be "
        "calculated without the answer, 'helpful' when it only sharpens a figure. unlocks names the measure "
        "the answer is for. Any data they give is added to the unit as spot readings you can cite with "
        "unit: paths.",
        {
            "questions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "question": {
                            "type": "string",
                            "description": "One figure, in plain words a plant owner uses, under 15 words. "
                            "No calculator, field or file names.",
                        },
                        "unit": {
                            "type": "string",
                            "description": "The unit to answer in: kW, h/yr, %, ₹, ₹/kWh",
                        },
                        "tier": {"type": "string", "enum": ["critical", "helpful"]},
                        "unlocks": {
                            "type": "string",
                            "description": "The saving it is for, as the owner would say it "
                            "(e.g. 'new expeller motors')",
                        },
                        "hint": {
                            "type": "string",
                            "description": "What it means and where the owner finds it, under 15 words "
                            "(e.g. 'printed on the motor nameplate', 'on your monthly electricity bill')",
                        },
                        "example": {
                            "type": "string",
                            "description": "A typical value with its unit, from a precedent if you have "
                            "one (e.g. '6,000 h/yr', '70%')",
                        },
                    },
                    "required": ["question", "tier"],
                },
            }
        },
        ["questions"],
    ),
    "withdraw_measure": _function(
        "withdraw_measure",
        "Remove a measure you proposed, when the owner rejects it or new data shows it doesn't apply.",
        {"title": STRING, "reason": STRING},
        ["title", "reason"],
    ),
}
PROJECT_LIFE = re.compile(r"(project|analysis)[ _]*(life|period)", re.I)
EQUIPMENT_PROPERTY = {
    "type": "string",
    "description": "The equipment the measure acts on, by its name in the unit (e.g. 'Boiler 1'). Two "
    "measures on the same equipment are alternatives or must be stacked, never added.",
}


class Toolset:
    def __init__(
        self,
        state: AuditState,
        search: SearchFn,
        get_case: CaseFn,
        researcher: WebResearcher | None = None,
        unit: UnitBaseline | None = None,
        answerer: Answerer | None = None,
        interactive: bool = False,
        max_ask_rounds: int | None = None,
        variant: str | None = None,
    ) -> None:
        variants.check(variant)
        self.state = state
        self.variant = variant
        self.interactive = interactive
        # The web app allows one round of questions: owners found repeated rounds slow and confusing.
        self.max_ask_rounds = max_ask_rounds
        self.ask_rounds = 0
        self._search = search
        self._get_case = get_case
        self._researcher = researcher
        self._answerer = answerer
        self.unit = unit or UnitBaseline(unit_name="", sector="", cluster="")
        # Ranks cases from the unit's own industry higher when they match the query equally well.
        self._prefer = unit.sector.replace("_", " ") if unit and unit.sector else None
        self._sources = SourceResolver(
            self.unit, self._retrieved_case, self._run_outputs, allow_stated=variant == "free_inputs"
        )

    def specs(self) -> list[dict[str, Any]]:
        hidden = variants.hidden_tools(self.variant)
        if not (self.state.web_enabled and self._researcher is not None):
            hidden.add("research_web")
        if self._answerer is None:
            hidden.add("ask_user")
        specs = [t for t in TOOL_SPECS if t["function"]["name"] not in hidden]
        if self.variant == "no_calculators":
            specs.append(variants.STATED_MEASURE_SPEC)
        if not self.interactive:
            return specs
        specs = [INTERACTIVE_SPECS.get(t["function"]["name"], t) for t in specs]
        propose = next(t for t in specs if t["function"]["name"] == "propose_measure")
        propose = json.loads(json.dumps(propose))
        propose["function"]["parameters"]["properties"]["equipment"] = EQUIPMENT_PROPERTY
        indicative = next(t for t in specs if t["function"]["name"] == "propose_indicative")
        indicative = json.loads(json.dumps(indicative))
        indicative["function"]["parameters"]["properties"]["equipment"] = EQUIPMENT_PROPERTY
        swapped = {"propose_measure": propose, "propose_indicative": indicative}
        return [swapped.get(t["function"]["name"], t) for t in specs] + [
            INTERACTIVE_SPECS["withdraw_measure"]
        ]

    def dispatch(self, name: str, arguments: dict[str, Any]) -> str:
        handler = getattr(self, f"_tool_{name}", None)
        if handler is None or name not in self._names():
            return _error(f"unknown tool {name!r}")
        arguments, bad = _coerce_lists(handler, arguments)
        if bad:
            return _error(f"bad arguments for {name}: {', '.join(bad)} must be a JSON array, not a string")
        try:
            return json.dumps(handler(**arguments), default=str)
        except TypeError as exc:
            return _error(f"bad arguments for {name}: {exc}")
        except (AttributeError, ValueError) as exc:
            # A malformed argument (e.g. a nested dict where a source string belongs) must come back to the
            # agent to fix, not end the audit.
            return _error(f"bad arguments for {name}: {exc}")

    def _names(self) -> set[str]:
        return {t["function"]["name"] for t in self.specs()}

    def _tool_search_cases(self, query: str, family: str | None = None) -> dict[str, Any]:
        chunks = self._search(
            query,
            exclude_cluster=self.state.exclude_cluster,
            top_k=SEARCH_TOP_K,
            family=family,
            prefer=self._prefer,
        )
        for chunk in chunks:
            self.state.seen_cases[chunk.source_id] = chunk
        return {"cases": [{"case_id": c.source_id, "type": c.source_type, "card": c.text} for c in chunks]}

    def _tool_get_case(self, case_id: str) -> dict[str, Any]:
        if case_id.startswith("web:"):
            web = self.state.web_cases.get(case_id)
            return web.model_dump() if web else _fail(f"no web case {case_id}")
        if case_id not in self.state.seen_cases:
            return _fail(f"{case_id} has not come up in a search; search first")
        record = self._get_case(case_id)
        if record is None:
            return _fail(f"no case {case_id}")
        return record.model_dump(exclude={"baseline_fields", "formula", "human_verified"})

    def _tool_list_calculators(self) -> dict[str, Any]:
        return {
            "calculators": [
                {
                    "name": s.name,
                    "purpose": s.description,
                    "required_inputs": [
                        f"{f.name} ({f.unit})" if f.unit else f.name for f in s.input_fields if f.required
                    ],
                }
                for s in calculators.list_specs()
            ]
        }

    def _tool_get_calculator_schema(self, name: str) -> dict[str, Any]:
        try:
            return calculators.get_input_schema(name)
        except KeyError as exc:
            return _fail(str(exc))

    def _tool_run_calculator(
        self, name: str, inputs: dict[str, Any], input_sources: dict[str, str]
    ) -> dict[str, Any]:
        missing = sorted(set(inputs) - set(input_sources))
        if missing:
            return _fail(f"input_sources must cover every input; missing: {missing}")
        if self.interactive and (life := self._owner_project_life()) and "project_life_years" in inputs:
            # The standard life is for when the owner gave none; theirs decides the NPV and IRR.
            input_sources = {**input_sources, "project_life_years": life}
        resolved = {}
        for key, value in inputs.items():
            try:
                resolved[key] = self._sources.resolve(value, input_sources[key])
            except SourceError as exc:
                return _fail(f"{key}: {exc}")
        if self.interactive and isinstance(resolved.get("project_life_years"), float):
            resolved["project_life_years"] = int(resolved["project_life_years"])  # readings are floats
        try:
            result = calculators.run(name, resolved)
        except (KeyError, ValueError) as exc:
            return _fail(str(exc))
        run_id = f"run{len(self.state.runs) + 1}"
        self.state.runs[run_id] = (result, dict(input_sources))
        return {"run_id": run_id, "outputs": result.outputs, "trace": result.trace}

    def _owner_project_life(self) -> str | None:
        """The unit: path of a project life the owner gave (the latest one), or None."""
        for i, reading in reversed(list(enumerate(self.unit.spot_readings))):
            if PROJECT_LIFE.search(reading.parameter) and reading.value >= 1 and reading.value % 1 == 0:
                return f"unit:spot_readings[{i}].value"
        return None

    def _tool_research_web(self, question: str) -> dict[str, Any]:
        cases = self._researcher.research(question, first_id=len(self.state.web_cases) + 1)
        for case in cases:
            self.state.web_cases[case.id] = case
        return {"web_cases": [c.model_dump() for c in cases]}

    def _tool_propose_measure(
        self,
        title: str,
        family: str,
        description: str,
        calculation_run: str,
        cited_cases: list[str],
        finance_run: str | None = None,
        co2_run: str | None = None,
        missing_inputs: list[str] | None = None,
        equipment: str | None = None,
    ) -> dict[str, Any]:
        if family not in FAMILIES:
            return _fail(f"family must be one of {FAMILIES}")
        for run_id in filter(None, (calculation_run, finance_run, co2_run)):
            if run_id not in self.state.runs:
                return _fail(f"{run_id} is not a calculator run from this audit")
        if "annual_cost_savings" not in self.state.runs[calculation_run][0].outputs:
            return _fail(
                f"{calculation_run} has no annual_cost_savings; use the run that computes the saving"
            )
        unknown = [c for c in cited_cases if not self._known_case(c)]
        if unknown:
            return _fail(f"cited cases were not retrieved in this audit: {unknown}")
        # Proposing again under the same title replaces the measure: that is how a flagged measure is fixed.
        self.state.proposals = [p for p in self.state.proposals if p.title != title]
        self.state.proposals.append(
            Proposal(
                title=title,
                family=family,
                description=description,
                calculation_run=calculation_run,
                finance_run=finance_run,
                co2_run=co2_run,
                cited_cases=cited_cases,
                missing_inputs=missing_inputs or [],
                equipment=equipment,
            )
        )
        return {"accepted": True, "measures_so_far": len(self.state.proposals)}

    def _tool_propose_indicative(
        self,
        title: str,
        family: str,
        description: str,
        cited_cases: list[str],
        data_needed: list[str],
        equipment: str | None = None,
    ) -> dict[str, Any]:
        if family not in FAMILIES:
            return _fail(f"family must be one of {FAMILIES}")
        if not cited_cases and self.variant != "no_retrieval":
            return _fail("cite at least one precedent that supports this measure")
        unknown = [c for c in cited_cases if not self._known_case(c)]
        if unknown:
            return _fail(f"cited cases were not retrieved in this audit: {unknown}")
        self.state.proposals.append(
            Proposal(
                title, family, description, None, None, None, list(cited_cases), list(data_needed), equipment
            )
        )
        return {"accepted": True}

    def _tool_propose_stated_measure(
        self,
        title: str,
        family: str,
        description: str,
        annual_cost_savings: float,
        cited_cases: list[str],
        investment: float | None = None,
        payback_years: float | None = None,
    ) -> dict[str, Any]:
        if family not in FAMILIES:
            return _fail(f"family must be one of {FAMILIES}")
        unknown = [c for c in cited_cases if not self._known_case(c)]
        if unknown:
            return _fail(f"cited cases were not retrieved in this audit: {unknown}")
        self.state.proposals = [p for p in self.state.proposals if p.title != title]
        self.state.proposals.append(
            Proposal(
                title=title,
                family=family,
                description=description,
                calculation_run=None,
                finance_run=None,
                co2_run=None,
                cited_cases=cited_cases,
                missing_inputs=[],
                stated_savings=float(annual_cost_savings),
                stated_investment=None if investment is None else float(investment),
                stated_payback=None if payback_years is None else float(payback_years),
            )
        )
        return {"accepted": True, "measures_so_far": len(self.state.proposals)}

    def _tool_ask_user(self, questions: list) -> dict[str, Any]:
        if self.max_ask_rounds is not None and self.ask_rounds >= self.max_ask_rounds:
            return _fail(
                "You already asked the owner once. Borrow the figure from a precedent case (list it in "
                "missing_inputs, so the measure is estimated) or use propose_indicative."
            )
        self.ask_rounds += 1
        if self.interactive:
            bad = [
                q
                for q in questions
                if not isinstance(q, dict) or q.get("tier") not in ("critical", "helpful")
            ]
            if bad:
                return _fail("each question needs 'question' and a tier of 'critical' or 'helpful'")
        self.state.questions += [q["question"] if isinstance(q, dict) else q for q in questions]
        answers = self._answerer(questions)
        start = self.add_readings(answers)
        if not answers:
            return {"answers": [], "message": "The auditor has none of that data."}
        return {
            "answers": [
                {"source": f"unit:spot_readings[{start + i}].value", **a.model_dump(exclude_none=True)}
                for i, a in enumerate(answers)
            ]
        }

    def add_readings(self, readings: list[SpotReading]) -> int:
        """Adds readings to the unit; returns the index of the first, for unit:spot_readings[i] sources."""
        start = len(self.unit.spot_readings)
        self.unit = self.unit.model_copy(update={"spot_readings": self.unit.spot_readings + readings})
        self._sources.set_unit(self.unit)
        return start

    def _tool_withdraw_measure(self, title: str, reason: str) -> dict[str, Any]:
        if not any(p.title == title for p in self.state.proposals):
            return _fail(f"no measure titled {title!r}; titles are {[p.title for p in self.state.proposals]}")
        self.state.proposals = [p for p in self.state.proposals if p.title != title]
        self.state.notes.append(f"Withdrew {title}: {reason}")
        return {"withdrawn": True}

    def _tool_add_note(self, text: str, cited_cases: list[str] | None = None) -> dict[str, Any]:
        unknown = [c for c in cited_cases or [] if not self._known_case(c)]
        if unknown:
            return _fail(f"cited cases were not retrieved in this audit: {unknown}")
        self.state.notes.append(text + (f" [{', '.join(cited_cases)}]" if cited_cases else ""))
        return {"accepted": True}

    def _tool_finish(self) -> dict[str, Any]:
        self.state.finished = True
        return {"finished": True}

    def _retrieved_case(self, case_id: str) -> BaseModel | None:
        if case_id in self.state.web_cases:
            return self.state.web_cases[case_id]
        return self._get_case(case_id) if case_id in self.state.seen_cases else None

    def _run_outputs(self, run_id: str) -> dict[str, float] | None:
        run = self.state.runs.get(run_id)
        return run[0].outputs if run else None

    def _known_case(self, case_id: str) -> bool:
        return case_id in self.state.seen_cases or case_id in self.state.web_cases


def _fail(message: str) -> dict[str, Any]:
    return {"error": message}


def _error(message: str) -> str:
    return json.dumps(_fail(message))


def _coerce_lists(handler: Callable, arguments: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Models sometimes send a list argument as a JSON-encoded string ('["a", "b"]'). Decode those; any
    other string where a list belongs goes back to the agent, since it would otherwise be stored as-is and
    fail only when the final report is built, ending the audit."""
    annotations = inspect.get_annotations(handler)
    fixed, bad = dict(arguments), []
    for key, value in arguments.items():
        if not isinstance(value, str) or "list" not in str(annotations.get(key, "")):
            continue
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            decoded = None
        if isinstance(decoded, list):
            fixed[key] = decoded
        else:
            bad.append(key)
    return fixed, bad
