"""After an audit, the agent ranks every measure family for the unit, not only the ones it proposed.

Task 1 scores which measures an auditor would recommend. The report lists only what the agent chose to
cost or cite (a median of 3 per cluster unit, against 5 families in a cluster's DPRs), which caps the
agent at any cutoff above that. One extra turn on the finished conversation gives a full ranking without
changing the audit itself: the measures, and so every savings figure, are fixed before this runs."""

from contracts import FAMILIES
from shared import LLMClient, get_logger

logger = get_logger(__name__)

RANK_SPEC = {
    "type": "function",
    "function": {
        "name": "rank_families",
        "description": "Rank measure families by how likely an expert auditor would recommend each for "
        "this unit, most likely first.",
        "parameters": {
            "type": "object",
            "properties": {
                "families": {
                    "type": "array",
                    "items": {"type": "string", "enum": FAMILIES},
                    "description": "Every family, most likely first.",
                }
            },
            "required": ["families"],
        },
    },
}

REQUEST = (
    "The audit is finished. Now rank every measure family for this unit with rank_families, most likely "
    "first: the families an expert auditor writing detailed project reports for this unit's cluster "
    "would recommend. Use what you learned: the unit's equipment and energy use, and the precedents you "
    "found. Families you proposed belong near the top, but include the ones you could not cost or did not "
    "get to. Rank all families."
)


def rank_families(llm: LLMClient, messages: list[dict], proposed: list[str]) -> list[str]:
    """The agent's ranking of every family. Proposed families it leaves out go first, in report order, and
    families it never names go last, so the list always covers every family."""
    turn = llm.chat([*messages, {"role": "user", "content": REQUEST}], [RANK_SPEC])
    named = next((c.arguments.get("families") for c in turn.tool_calls if c.name == "rank_families"), None)
    if not isinstance(named, list):
        logger.warning("rank_families not called; falling back to the report order")
        named = []
    ranked = [f for f in dict.fromkeys(named) if f in FAMILIES]
    missing_proposed = [f for f in dict.fromkeys(proposed) if f not in ranked]
    rest = [f for f in FAMILIES if f not in ranked and f not in missing_proposed]
    return missing_proposed + ranked + rest
