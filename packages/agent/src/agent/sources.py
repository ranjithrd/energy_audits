"""Resolves the source the model gives for each calculator input, so numbers come from data and code
rather than from the model's text.

- unit:<path>          read from the audited unit, e.g. unit:equipment[2].nameplate_kw; substituted by code.
- run:<id>.<output>    an output of an earlier calculator run; substituted by code.
- derived:<formula>    arithmetic over {source} placeholders, e.g.
                       derived:{unit:spot_readings[3].value} / {unit:equipment[0].nameplate_kw} * 100;
                       evaluated by code.
- case:<id>            an assumption from a retrieved case; the value must appear in that case.
- constant:<name>      a named entry in CONSTANTS, substituted by code; a text input (a fuel name, a basis)
                       may use constant: with any label, since labels carry no number.
- stated:<why>         the model's own value, unchecked. Only in the free_inputs ablation (allow_stated).

A derived formula may contain bare numbers only if they are unit conversions (shared.CONVERSION_FACTORS).
"""

import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel
from shared import safe_eval, unknown_literals

PLACEHOLDER = re.compile(r"\{([^{}]+)\}")
PATH_PART = re.compile(r"([A-Za-z_]\w*)(?:\[(\d+)\])?")
# Cases print rounded figures; a borrowed value within this relative distance counts as the same number.
CASE_MATCH_TOLERANCE = 0.005
# Physical conversions, plus the two finance assumptions every measure shares. The finance values follow
# the BEE DPRs in the corpus, which mostly use a 10% discount rate over 5-8 years.
CONSTANTS: dict[str, float] = {
    "kcal_per_kwh": 860.0,
    "kj_per_kcal": 4.1868,
    "kw_per_hp": 0.746,
    "hours_per_year": 8760.0,
    "specific_heat_water_kcal_per_kg_c": 1.0,
    "water_density_kg_per_litre": 1.0,
    "air_density_kg_per_m3": 1.2,
    "latent_heat_steam_kcal_per_kg": 540.0,
    "discount_rate_pct": 10.0,
    "project_life_years": 8,
}


class SourceError(ValueError):
    pass


def _numbers(value: Any) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, int | float):
        return [float(value)]
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numbers(v)]
    if isinstance(value, list):
        return [n for v in value for n in _numbers(v)]
    return []


def unit_value(unit: dict[str, Any], path: str) -> Any:
    node: Any = unit
    for name, index in PATH_PART.findall(path.replace("unit.", "", 1)):
        if not isinstance(node, dict) or name not in node:
            raise SourceError(f"unit has no field {name!r} in {path!r}")
        node = node[name]
        if index:
            if not isinstance(node, list) or int(index) >= len(node):
                raise SourceError(f"unit field {name!r} has no item [{index}] in {path!r}")
            node = node[int(index)]
    if node is None:
        raise SourceError(f"unit field {path!r} is empty")
    return node


class SourceResolver:
    def __init__(
        self,
        unit: BaseModel,
        case_data: Callable[[str], BaseModel | None],
        run_outputs: Callable[[str], dict[str, float] | None],
        allow_stated: bool = False,
    ) -> None:
        self.allow_stated = allow_stated
        self.set_unit(unit)
        self._case_data = case_data
        self._run_outputs = run_outputs

    def set_unit(self, unit: BaseModel) -> None:
        """Called again when the user adds data mid-audit, so unit: paths see it."""
        self._unit = unit.model_dump()

    def resolve(self, value: Any, source: str) -> Any:
        """The value the calculator should get for an input with this source."""
        kind, _, ref = source.partition(":")
        if kind == "unit":
            return unit_value(self._unit, ref)
        if kind == "run":
            return self._run_output(ref)
        if kind == "derived":
            return self._derived(ref)
        if kind == "case":
            self._check_case(value, ref)
            return value
        if kind == "stated" and self.allow_stated:
            return value
        if kind == "constant":
            if isinstance(value, str):
                return value
            if ref not in CONSTANTS:
                raise SourceError(
                    f"unknown constant {ref!r}; numeric constants are {sorted(CONSTANTS)}. Any other figure "
                    "needs a unit, run, derived or case source"
                )
            return CONSTANTS[ref]
        raise SourceError(f"unknown source {source!r}; use unit:, run:, derived:, case: or constant:")

    def _run_output(self, ref: str) -> float:
        run_id, _, output = ref.partition(".")
        outputs = self._run_outputs(run_id)
        if outputs is None:
            raise SourceError(f"no calculator run {run_id!r} in this audit")
        if output not in outputs:
            raise SourceError(f"{run_id} has no output {output!r}; it has {sorted(outputs)}")
        return outputs[output]

    def _derived(self, formula: str) -> float:
        names: dict[str, float] = {}

        def bind(match: re.Match) -> str:
            source = match.group(1)
            if source.startswith(("derived:", "case:")):
                raise SourceError(
                    f"a derived formula may only use unit:, run: and constant: placeholders, not {source!r}"
                )
            resolved = self.resolve(None, source)
            if isinstance(resolved, bool) or not isinstance(resolved, int | float):
                raise SourceError(f"{source} is not a number")
            name = f"v{len(names)}"
            names[name] = float(resolved)
            return name

        expression = PLACEHOLDER.sub(bind, formula)
        try:
            if stray := unknown_literals(expression):
                raise SourceError(
                    f"derived formula {formula!r} has numbers {stray} that are not unit conversions; "
                    "give each figure its own source (a unit, run or case value) instead"
                )
            return safe_eval(expression, names)
        except (ValueError, KeyError, SyntaxError, ZeroDivisionError) as exc:
            raise SourceError(f"cannot evaluate derived formula {formula!r}: {exc}") from exc

    def _check_case(self, value: Any, case_id: str) -> None:
        record = self._case_data(case_id)
        if record is None:
            raise SourceError(f"{case_id} was not retrieved in this audit")
        if isinstance(value, bool) or not isinstance(value, int | float):
            return
        stated = _numbers(record.model_dump())
        if not any(abs(s - value) <= CASE_MATCH_TOLERANCE * max(abs(value), 1e-9) for s in stated):
            raise SourceError(
                f"{value} does not appear in {case_id}. Borrow a number the case states, or compute it with "
                "derived: from unit and run values"
            )
