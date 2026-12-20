"""Baselines for Tasks 1-3. Each returns a ranked list of DPRRecords: `technology` is the
proposed measure and the numeric fields are its savings estimate. Non-LLM baselines never
compute anything; they copy a per-technology prototype built from the training DPRs."""

import json
import re
from collections import Counter, defaultdict
from statistics import median

from contracts import DPRRecord, UnitBaseline
from shared import LLMClient

from evaluation.profiles import equipment_technologies

_NUMERIC_FIELDS = (
    "annual_savings_value",
    "investment",
    "payback_years",
    "irr",
    "npv",
    "co2_savings_tonnes_per_year",
)


def _ranked_by_count(technologies: list[str]) -> list[str]:
    counts = Counter(technologies)
    return sorted(counts, key=lambda t: (-counts[t], t))


def _prototype(technology: str, train: list[DPRRecord], method: str) -> DPRRecord:
    same = [r for r in train if r.technology == technology]
    numbers = {}
    for field in _NUMERIC_FIELDS:
        values = [getattr(r, field) for r in same if getattr(r, field) is not None]
        numbers[field] = median(values) if values else None
    units = [r.annual_savings_unit for r in same if r.annual_savings_unit]
    return DPRRecord(
        dpr_id=f"baseline:{method}:{technology}",
        cluster="baseline",
        technology=technology,
        calculator_name=_ranked_by_count([r.calculator_name for r in same])[0],
        formula=f"median of {len(same)} training DPRs",
        annual_savings_unit=_ranked_by_count(units)[0] if units else None,
        source_document=f"baseline:{method}",
        **numbers,
    )


def most_popular_baseline(train: list[DPRRecord]) -> list[DPRRecord]:
    ranked = _ranked_by_count([r.technology for r in train])
    return [_prototype(t, train, "most_popular") for t in ranked]


def copy_median_savings(record: DPRRecord, train: list[DPRRecord]) -> DPRRecord | None:
    """Task 2 floor: the most-popular prototype of the record's own technology."""
    if not any(r.technology == record.technology for r in train):
        return None
    return _prototype(record.technology, train, "copy_median_savings")


def nearest_cluster_copy_baseline(unit: UnitBaseline, train: list[DPRRecord]) -> list[DPRRecord]:
    owned = equipment_technologies(unit)
    by_cluster: dict[str, list[str]] = defaultdict(list)
    for r in train:
        by_cluster[r.cluster].append(r.technology)
    if not by_cluster:
        return []

    def jaccard(cluster: str) -> float:
        techs = set(by_cluster[cluster])
        return len(techs & owned) / len(techs | owned)

    nearest = min(sorted(by_cluster), key=lambda c: -jaccard(c))
    return [_prototype(t, train, "nearest_cluster_copy") for t in _ranked_by_count(by_cluster[nearest])]


def trained_classifier_baseline(
    unit: UnitBaseline, train: list[DPRRecord], train_units: dict[str, UnitBaseline]
) -> list[DPRRecord]:
    techs_by_cluster: dict[str, set[str]] = defaultdict(set)
    for r in train:
        techs_by_cluster[r.cluster].add(r.technology)
    feature_count: Counter[str] = Counter()
    cooc: Counter[tuple[str, str]] = Counter()
    for cluster, techs in techs_by_cluster.items():
        if cluster not in train_units:
            continue
        for feature in equipment_technologies(train_units[cluster]):
            feature_count[feature] += 1
            for tech in techs:
                cooc[feature, tech] += 1

    owned = equipment_technologies(unit)
    known = [f for f in owned if f in feature_count]
    prior = Counter(r.technology for r in train)

    def score(tech: str) -> float:
        # Laplace-smoothed P(tech | feature), averaged over the unit's features seen in training.
        likelihood = (
            sum((cooc[f, tech] + 1) / (feature_count[f] + 2) for f in known) / len(known) if known else 0.0
        )
        return likelihood + (1.0 if tech in owned else 0.0) + prior[tech] / len(train)

    ranked = sorted(prior, key=lambda t: (-score(t), t))
    return [_prototype(t, train, "trained_classifier") for t in ranked]


def _parse_llm_measures(text: str, allowed: set[str], method: str, with_numbers: bool) -> list[DPRRecord]:
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if not match:
        return []
    try:
        items = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    out = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("technology"), str):
            continue
        tech = item["technology"].lower()
        if tech not in allowed:
            continue
        numbers = {}
        if with_numbers:
            for field in ("annual_savings_value", "investment", "payback_years"):
                value = item.get(field)
                # bool is an int subclass; a stated `true` is not a number.
                if isinstance(value, int | float) and not isinstance(value, bool):
                    numbers[field] = float(value)
        out.append(
            DPRRecord(
                dpr_id=f"baseline:{method}:{tech}",
                cluster="baseline",
                technology=tech,
                calculator_name="none",
                formula="stated by the LLM",
                source_document=f"baseline:{method}",
                **numbers,
            )
        )
    return out


def _unit_prompt(unit: UnitBaseline, technologies: list[str], ask: str) -> str:
    return (
        "You are an industrial energy auditor. Facility (JSON):\n"
        f"{unit.model_dump_json(exclude={'energy_bills'})}\n\n"
        f"Allowed technologies: {', '.join(sorted(technologies))}\n"
        f"Recommend energy-saving measures, best first. Reply with only a JSON list {ask}."
    )


def closed_book_llm_baseline(unit: UnitBaseline, llm: LLMClient, technologies: list[str]) -> list[DPRRecord]:
    prompt = _unit_prompt(unit, technologies, '[{"technology": ...}]')
    return _parse_llm_measures(llm.complete(prompt), set(technologies), "closed_book_llm", False)


def llm_arithmetic_baseline(unit: UnitBaseline, llm: LLMClient, technologies: list[str]) -> list[DPRRecord]:
    prompt = _unit_prompt(
        unit,
        technologies,
        '[{"technology": ..., "annual_savings_value": ..., "investment": ..., "payback_years": ...}]',
    )
    return _parse_llm_measures(llm.complete(prompt), set(technologies), "llm_arithmetic", True)


def llm_arithmetic_for_record(record: DPRRecord, llm: LLMClient) -> DPRRecord | None:
    """Task 2: the LLM gets the same inputs the calculator gets and does the arithmetic itself."""
    prompt = (
        "You are an industrial energy auditor.\n"
        f"Technology: {record.technology}\n"
        f"Inputs: {json.dumps(record.calculator_inputs)}\n"
        f"Calculator method: {record.calculator_name}\n"
        f"Investment: {record.investment}\n"
        "Compute the annual savings (currency per year) and payback. Reply with only a JSON list "
        '[{"technology": "' + record.technology + '", "annual_savings_value": ..., '
        '"investment": ..., "payback_years": ...}].'
    )
    parsed = _parse_llm_measures(llm.complete(prompt), {record.technology}, "llm_arithmetic", True)
    return parsed[0] if parsed else None
