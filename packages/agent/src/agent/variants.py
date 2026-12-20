"""Ablations of the evaluated agent. Each removes one component, so a Task 3 run with it shows what that
component is worth:

- no_retrieval: no precedent search. The agent has the unit, the calculators and the constants only.
- free_inputs: the source rules are lifted. Any calculator input may use a "stated:" source, whose value
  code accepts unchecked; scoring counts the inputs the agent typed this way.
- no_calculators: no calculators. The agent states each measure's saving, investment and payback itself,
  as Task 2's arithmetic baseline did, but with the whole audit around it.

The default (None) is the agent the paper evaluated; nothing here changes it.
"""

from typing import Any

VARIANTS = ("no_retrieval", "free_inputs", "no_calculators")

PROMPT_CHANGES = {
    "no_retrieval": """

This audit runs WITHOUT the precedent database: search_cases and get_case are not available, and there are
no cases to cite or borrow from. Use the unit's own data, the listed constants and the calculators. Where
a figure a calculator needs is missing from the unit, propose the measure with propose_indicative
(cited_cases may be empty) and list the data that would quantify it.""",
    "free_inputs": """

In this audit the source rules are relaxed: besides unit:, run:, derived:, case: and constant:, any
calculator input may use the source "stated:<why>", and the value you give is used as it is, unchecked.
Use it for a figure you know or judge reasonable but cannot otherwise source.""",
    "no_calculators": """

This audit runs WITHOUT calculators: list_calculators, get_calculator_schema and run_calculator are not
available, and rule 1 does not apply. Work out each measure's annual saving (Rs/yr), investment (Rs) and
payback (years) yourself from the unit's data and the precedents, and record them with
propose_stated_measure. Use propose_indicative when you cannot estimate a saving.""",
}

HIDDEN_TOOLS = {
    "no_retrieval": {"search_cases", "get_case"},
    "no_calculators": {"list_calculators", "get_calculator_schema", "run_calculator", "propose_measure"},
}

STATED_MEASURE_SPEC: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "propose_stated_measure",
        "description": "Add a measure to the report with the figures you worked out yourself.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "family": {"type": "string"},
                "description": {"type": "string"},
                "annual_cost_savings": {"type": "number", "description": "Rs per year"},
                "investment": {"type": "number", "description": "Rs"},
                "payback_years": {"type": "number"},
                "cited_cases": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "family", "description", "annual_cost_savings", "cited_cases"],
        },
    },
}


def check(variant: str | None) -> None:
    if variant is not None and variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}; choose from {VARIANTS}")


def hidden_tools(variant: str | None) -> set[str]:
    return HIDDEN_TOOLS.get(variant, set()) if variant else set()


def prompt_change(variant: str | None) -> str:
    return PROMPT_CHANGES.get(variant, "") if variant else ""
