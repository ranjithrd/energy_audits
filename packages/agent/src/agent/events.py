"""The events the live app shows: one per agent step, measure, message or question.

An event is a plain dict so it can go straight to JSON over SSE. Every event has a "type"; a step
event also carries a one-line summary for the chat and the full arguments and result for its detail.
"""

from collections.abc import Callable
from typing import Any

EventSink = Callable[[dict[str, Any]], None]


class AuditStopped(Exception):
    """Ends a running audit early: the user pressed Stop, or it reached its spend cap."""


def step_event(tool: str, arguments: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "step",
        "tool": tool,
        "summary": summarize(tool, arguments, result),
        "ok": "error" not in result,
        "arguments": arguments,
        "result": result,
    }


def summarize(tool: str, arguments: dict[str, Any], result: dict[str, Any]) -> str:
    if "error" in result:
        return f"{_ACTION.get(tool, tool)} failed: {result['error']}"
    match tool:
        case "search_cases":
            return (
                f'Searching cases for "{arguments.get("query", "")}" · {len(result.get("cases", []))} found'
            )
        case "get_case":
            return f"Reading case {arguments.get('case_id', '')}"
        case "get_calculator_schema":
            return f"Reading the {arguments.get('name', '')} calculator"
        case "run_calculator":
            outputs = result.get("outputs", {})
            saving = outputs.get("annual_cost_savings")
            tail = f" → ₹{saving:,.0f}/yr" if isinstance(saving, int | float) else ""
            return f"Running {arguments.get('name', '')} ({result.get('run_id', '')}){tail}"
        case "research_web":
            return f'Researching the web: "{arguments.get("question", "")}"'
        case "propose_measure" | "propose_indicative":
            return f"Proposing: {arguments.get('title', '')}"
        case "ask_user":
            n = len(arguments.get("questions", []))
            return f"Asking you {n} question{'s' if n != 1 else ''}"
        case "add_note":
            text = arguments.get("text", "")
            return f"Noting: {text[:90]}{'…' if len(text) > 90 else ''}"
    return _ACTION.get(tool, tool)


_ACTION = {
    "search_cases": "Searching cases",
    "get_case": "Reading a case",
    "list_calculators": "Listing calculators",
    "get_calculator_schema": "Reading a calculator",
    "run_calculator": "Running a calculator",
    "research_web": "Researching the web",
    "propose_measure": "Proposing a measure",
    "propose_indicative": "Proposing a measure",
    "ask_user": "Asking you",
    "add_note": "Adding a note",
    "finish": "Finished the audit",
}
