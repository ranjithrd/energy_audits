"""Stands in for the human auditor when the agent asks for data during evaluation.

It holds facts the unit was not given (the rest of a DPR's baseline) and hands over the ones a question
asks for. The model only picks fact numbers from the list, so every answer is a real figure from the DPR;
it cannot invent one. A fact is handed over once.
"""

import json
import re

from contracts import SpotReading
from shared import LLMClient

PROMPT = """You are a plant auditor answering an energy consultant's questions about your unit. You may
answer only with facts from the numbered list you are given. Reply JSON only: {"facts": [numbers]} with
the facts that answer the questions; {"facts": []} if none do. Never pick a fact that does not answer a
question."""

# Rated sizes and prices are what a plant can give without measuring anything; the unit starts with them.
GIVEN_UP_FRONT = re.compile(r"rated|rating|capacity|hp\b|\bkva\b|cost|price|tariff|rate")


def split_facts(readings: list[SpotReading]) -> tuple[list[SpotReading], list[SpotReading]]:
    """(given up front, held back until asked) for a thin starting unit."""
    given = [r for r in readings if GIVEN_UP_FRONT.search(f"{r.parameter} {r.unit}".lower())]
    return given, [r for r in readings if r not in given]


class SimulatedAuditor:
    def __init__(self, hidden: list[SpotReading], llm: LLMClient) -> None:
        self.hidden = list(hidden)
        self._llm = llm
        self.answered: list[SpotReading] = []

    def __call__(self, questions: list[str]) -> list[SpotReading]:
        if not self.hidden:
            return []
        listing = "\n".join(f"{i}. {r.parameter} = {r.value:g} {r.unit}" for i, r in enumerate(self.hidden))
        reply = self._llm.complete(
            "Questions:\n" + "\n".join(f"- {q}" for q in questions) + f"\n\nFacts you have:\n{listing}",
            system=PROMPT,
            json_mode=True,
        )
        picked = sorted({i for i in _indices(reply) if 0 <= i < len(self.hidden)})
        answers = [self.hidden[i] for i in picked]
        self.hidden = [r for i, r in enumerate(self.hidden) if i not in picked]
        self.answered += answers
        return answers


def _indices(reply: str) -> list[int]:
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    try:
        facts = json.loads(match.group())["facts"] if match else []
    except (json.JSONDecodeError, KeyError, TypeError):
        return []
    return [f for f in facts if isinstance(f, int)]
