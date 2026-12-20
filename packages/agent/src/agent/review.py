"""A second model that checks the agent's quantified measures for the mistakes a senior auditor would catch:
savings not net of the new equipment's running costs, a precedent's figure used where the unit has its own,
unit and scale slips, mismatched precedents, double counting.

It only reports problems. The agent fixes them under the same sourcing rules, so the reviewer can never
put a number into the report.
"""

import json
import re

from contracts import UnitBaseline
from shared import LLMClient

from agent.tools import AuditState

PROMPT = """You are a senior energy auditor reviewing a junior's calculated measures before the report goes
out. For each measure you see the unit's data, the calculator inputs with where each came from, the
calculator's working, and the precedent cases it cites. Flag only problems that would change the saving
by more than about 10% or make it misleading:
- the saving is not net of running costs the new equipment adds (electricity for fans or blowers, fuel,
  a generator's fuel and upkeep) when the unit or the precedent shows them;
- a value borrowed from a case when the unit's own data gives it, or a case value from equipment of a very
  different type or size;
- a unit or scale slip: per-day used as annual, lakh read as rupees, hp as kW, a ratio as a percentage;
- the wrong method for the measure, or two measures claiming the same saving on the same equipment.
Say what is wrong and how to fix it, citing unit fields or case ids. Do not restate correct measures.
Reply JSON only: {"issues": [{"measure": "<title>", "problem": "...", "fix": "..."}]}; {"issues": []} if
the measures are sound."""


class Reviewer:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    def review(self, unit: UnitBaseline, state: AuditState) -> list[str]:
        measures = []
        for proposal in state.proposals:
            if proposal.calculation_run is None:
                continue
            result, sources = state.runs[proposal.calculation_run]
            measures.append(
                {
                    "title": proposal.title,
                    "family": proposal.family,
                    "calculator": result.calculator_name,
                    "inputs": {k: {"value": v, "source": sources.get(k)} for k, v in result.inputs.items()},
                    "working": result.trace,
                    "cited_cases": {
                        c: state.seen_cases[c].text for c in proposal.cited_cases if c in state.seen_cases
                    },
                }
            )
        if not measures:
            return []
        reply = self._llm.complete(
            json.dumps(
                {"unit": unit.model_dump(exclude_none=True), "measures": measures}, indent=1, default=str
            ),
            system=PROMPT,
            json_mode=True,
        )
        return [f"{i['measure']}: {i['problem']} Fix: {i.get('fix', '')}".strip() for i in _issues(reply)]


def _issues(reply: str) -> list[dict]:
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    try:
        issues = json.loads(match.group())["issues"] if match else []
    except (json.JSONDecodeError, KeyError, TypeError):
        return []
    return [i for i in issues if isinstance(i, dict) and "measure" in i and "problem" in i]
