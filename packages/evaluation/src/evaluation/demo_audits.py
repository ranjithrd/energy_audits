"""Records the web app's demo audits: one DPR audited in spec, full and ask mode, exactly as the
evaluation builds those units, with every agent message, tool step, question and answer kept so the
app can show the whole run. Paid: about a few cents for the three audits.
"""

import argparse
import json
import os
from pathlib import Path

from contracts import DPRRecord
from dotenv import load_dotenv
from shared import ApiLLMClient, read_jsonl

from evaluation.dpr_audits import _unit_for

DPR_ID = "dpr-ahmedabad-chemical-cluster-ah-2-new"
LABELS = {
    "spec": "Spec mode: Ahmedabad boiler (plant data + vendor spec)",
    "full": "Full mode: Ahmedabad boiler (plant data only)",
    "ask": "Ask mode: Ahmedabad boiler (rated sizes and prices, then questions)",
}


def record_one(record: DPRRecord, mode: str, llm: ApiLLMClient) -> dict:
    from agent.core import AGENT_MODEL, audit

    unit, answerer = _unit_for(record, mode, llm)
    events: list[dict] = []

    def ask(questions: list) -> list:
        texts = [q if isinstance(q, str) else q["question"] for q in questions]
        events.append({"type": "question", "questions": texts, "asked": [{"question": q} for q in texts]})
        answers = answerer(texts)
        text = "\n".join(f"{a.parameter.replace('_', ' ')}: {a.value:g} {a.unit}" for a in answers)
        events.append({"type": "message", "role": "user", "text": text or "I don't have those figures."})
        return answers

    agent_llm = ApiLLMClient(model=AGENT_MODEL, api_key=os.environ["OPENROUTER_API_KEY"])
    report = audit(
        unit,
        exclude_cluster=record.cluster,
        llm=agent_llm,
        answerer=ask if answerer else None,
        on_event=events.append,
    )
    print(f"{mode}: {len(report.measures)} measures, ${agent_llm.total_cost_usd:.3f}")
    return {"label": LABELS[mode], "unit": unit.model_dump(), "report": report.model_dump(), "events": events}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dprs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    load_dotenv()
    record = next(r for r in read_jsonl(args.dprs, DPRRecord) if r.dpr_id == DPR_ID)
    # The same helper model the evaluation uses to screen units and play the auditor.
    llm = ApiLLMClient(model="anthropic/claude-haiku-5.5", api_key=os.environ["OPENROUTER_API_KEY"])
    args.out.mkdir(parents=True, exist_ok=True)
    for mode in LABELS:
        sample = record_one(record, mode, llm)
        (args.out / f"{mode}-mode-ahmedabad-boiler.json").write_text(
            json.dumps(sample, indent=1, default=str)
        )


if __name__ == "__main__":
    main()
