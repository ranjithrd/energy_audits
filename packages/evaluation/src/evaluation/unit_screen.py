"""Finds DPR figures filed as baseline that actually describe the proposed system or its result (a
gasifier's planned generation, the new heater's fuel use), so a unit built from the DPR does not hand the
agent the answer. Extraction labels each figure's role, but a DPR's tables do not always separate the two.

One model call per DPR, cached in data/unit_screens/ and committed, so the evaluation is reproducible and
re-runs are free. The model only names figures; code removes them.
"""

import json
import re
from pathlib import Path

from contracts import DPRRecord
from data_pipeline.units import ROLE_FACTS
from shared import LLMClient

CACHE = Path(__file__).resolve().parents[2] / "data" / "unit_screens"

PROMPT = """You check facts taken from an energy-efficiency project report before they are shown to an
auditor who must work out the project on their own. Given the measure and the facts filed as the site's
current baseline, list the names of facts that actually describe the PROPOSED system or the project's
result (planned output, new equipment's consumption or efficiency, the saving, the new fuel), not the
site as it is today. Keep everything that an auditor could measure at the existing site.
Reply JSON only: {"proposal_facts": ["name", ...]}"""


def screened_out(record: DPRRecord, llm: LLMClient | None) -> frozenset[str]:
    cache = CACHE / f"{record.dpr_id}.json"
    if cache.exists():
        return frozenset(json.loads(cache.read_text()))
    if llm is None:
        return frozenset()
    facts = [i for i in record.inputs if i.role in ROLE_FACTS]
    listing = "\n".join(f"- {i.name} = {i.value:g} {i.unit} ({i.role})" for i in facts)
    reply = llm.complete(
        f"Measure: {record.measure_title}\n\nFacts:\n{listing}", system=PROMPT, json_mode=True
    )
    known = {i.name for i in facts}
    names = sorted(n for n in _names(reply) if n in known)
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(names, indent=1))
    return frozenset(names)


def _names(reply: str) -> list[str]:
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    try:
        names = json.loads(match.group())["proposal_facts"] if match else []
    except (json.JSONDecodeError, KeyError, TypeError):
        return []
    return [n for n in names if isinstance(n, str)]
