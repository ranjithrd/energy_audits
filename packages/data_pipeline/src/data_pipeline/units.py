"""Builds a typical UnitBaseline for each test cluster from its DPRs' baseline figures, for
leave-one-cluster-out evaluation. Only what an auditor would find on site goes in: equipment with its
rating and hours, the tariff, fuel prices and current efficiencies. Proposed systems, savings and costs
stay out, so the unit does not hand the agent the answer.

DPR input names vary between consultants, so each fact is read with a few deliberate patterns; an input
that matches none is simply not used."""

import argparse
import re
from collections import defaultdict
from pathlib import Path
from statistics import median

from contracts import DPRRecord, Equipment, SpotReading, Tariff, UnitBaseline
from shared import read_jsonl, write_jsonl

SECTORS = {
    "alwar-oil-mills-cluster": "edible_oil",
    "pali-textile-cluster": "textile_processing",
    "howrah-galvinising-and-wire-drawing-cluster": "galvanizing_wire_drawing",
    "gujarat-dairy-cluster": "dairy",
    "jorhat-tea-cluster": "tea_processing",
}
# Equipment type as an auditor would label it, from the measure's calculator family.
EQUIPMENT_TYPE = {
    "efficient_motor": "motor",
    "vfd": "motor",
    "pump": "pump",
    "fan_blower": "fan",
    "compressed_air": "compressor",
    "refrigeration": "refrigeration",
    "boiler_thermal": "boiler",
    "furnace_efficiency": "furnace",
    "induction_furnace": "furnace",
    # The DPR does not say which heater these apply to, and the measure must not leak through the label.
    "waste_heat_recovery": "thermal_system",
    "fuel_switch_gasifier": "thermal_system",
    "kiln_process_change": "kiln",
    "insulation": "thermal_system",
    "solar_renewable": "water_heater",
    "cogeneration_power": "power_supply",
    "lighting": "lighting",
    "process_equipment": "process_machine",
    "monitoring_control": "process_machine",
}


def sector(cluster: str) -> str:
    """The named sector for the original test clusters; otherwise the cluster's own words, e.g. "ganjam rice
    mill". Its place name stays: the unit is from that cluster, which is held out anyway."""
    return SECTORS.get(cluster, cluster.removesuffix("-cluster").replace("-", " "))


KW_NAME = re.compile(
    r"rated_kw|motor_rated_kw|(existing|measured|actual)_?(motor_)?(power|kw)|electricity_load|unit_\d+_measured_power"
)
HP_NAME = re.compile(r"rated_hp|motor_hp|^hp$")
TARIFF_NAME = re.compile(r"tariff|electricity_cost|cost_of_electricity|power_cost|electricity_rate")
HOURS_DAY_NAME = re.compile(r"(operating|working|running)?_?hours?_per_day|hrs_per_day")
DAYS_NAME = re.compile(r"(operating|working)_days")
FUEL_PRICE_UNIT = re.compile(r"rs\.?\s*/\s*(kg|litre|ltr|l|scm|m3|ton|tonne|mt)\b")


def _value(record: DPRRecord, pattern: re.Pattern, unit: str | None = None) -> float | None:
    for i in record.inputs:
        if pattern.search(i.name.lower()) and (unit is None or unit in i.unit.lower()):
            return i.value
    return None


def _equipment(record: DPRRecord) -> Equipment | None:
    kw = _value(record, KW_NAME, "kw")
    if kw is None and (hp := _value(record, HP_NAME)) is not None:
        kw = round(hp * 0.746, 2)
    hours = _value(record, re.compile(r"hours_per_year|operating_hours$"))
    if hours is not None and hours <= 24:
        hours = None  # a per-day figure under an annual-sounding name
    per_day, days = _value(record, HOURS_DAY_NAME), _value(record, DAYS_NAME)
    if hours is None and per_day and days:
        hours = per_day * days
    kind = EQUIPMENT_TYPE.get(record.technology)
    if kind is None or (kw is None and hours is None):
        return None
    # Named by type and size only: the measure title would tell the agent what the DPR proposed.
    name = f"{kind.replace('_', ' ')}" + (f", {kw:g} kW" if kw else "")
    return Equipment(name=name, type=kind, nameplate_kw=kw, operating_hours_per_year=hours)


# Names that describe the proposed system or the measure's result: kept out of a DPR's unit, or the unit
# would tell the agent what the DPR recommended.
PROPOSAL_NAME = re.compile(r"propos|new_|^ee_|_ee_|after|target|retrofit|replac|sav|payback|benefit|change")
ROLE_FACTS = {"baseline", "operating", "price"}


def _baseline_fuel(price_name: str, baseline_words: set[str]) -> bool:
    words = set(re.findall(r"[a-z]+", price_name.lower())) - {
        "price",
        "cost",
        "rate",
        "rs",
        "per",
        "kg",
        "litre",
    }
    return bool(words & baseline_words) or bool(re.search(r"electric|tariff|power", price_name.lower()))


def build_unit(cluster: str, records: list[DPRRecord]) -> UnitBaseline:
    equipment, seen = [], set()
    for record in records:
        item = _equipment(record)
        if item and (item.type, item.nameplate_kw) not in seen:
            seen.add((item.type, item.nameplate_kw))
            equipment.append(item)
    tariffs = [
        i.value
        for r in records
        for i in r.inputs
        if TARIFF_NAME.search(i.name.lower()) and "kwh" in i.unit.lower() and 1 < i.value < 30
    ]
    # A DPR also prices the fuel it proposes switching to; only fuels the cluster already burns are kept.
    baseline_words = {
        w
        for r in records
        for i in r.inputs
        if i.role == "baseline"
        for w in re.findall(r"[a-z]+", i.name.lower())
    }
    # No provenance notes: a DPR id names the held-out cluster's own measure, which would leak the answer.
    readings: list[SpotReading] = []
    for r in records:
        for i in r.inputs:
            name, unit = i.name.lower(), i.unit.lower()
            if PROPOSAL_NAME.search(name):
                continue
            if i.role == "baseline" and "efficien" in name and "%" in unit:
                readings.append(SpotReading(parameter=i.name, value=i.value, unit="%"))
            elif (
                i.role == "price" and FUEL_PRICE_UNIT.search(unit) and _baseline_fuel(i.name, baseline_words)
            ):
                readings.append(
                    SpotReading(
                        parameter=f"price_{i.name}",
                        value=i.value,
                        unit=i.unit,
                    )
                )
            elif re.search(r"gcv|calorific", name):
                readings.append(SpotReading(parameter=i.name, value=i.value, unit=i.unit))
    unique = {(x.parameter, x.value): x for x in readings}
    readings = list(unique.values())
    hours = [e.operating_hours_per_year for e in equipment if e.operating_hours_per_year]
    return UnitBaseline(
        unit_name=f"Typical unit, {cluster}",
        sector=sector(cluster),
        cluster=cluster,
        equipment=equipment,
        operating_hours_per_year=median(hours) if hours else None,
        spot_readings=readings,
        tariffs=[Tariff(utility="state discom", energy_rate_per_kwh=round(median(tariffs), 2))]
        if tariffs
        else [],
    )


def build_dpr_unit(record: DPRRecord, exclude: frozenset[str] = frozenset()) -> UnitBaseline:
    """One DPR's site as its auditor found it: the baseline, operating and price facts only. A price is kept
    only for a fuel the baseline already uses (or electricity), since a DPR also prices the fuel it proposes
    switching to."""
    facts = [
        i
        for i in record.inputs
        if i.role in ROLE_FACTS and not PROPOSAL_NAME.search(i.name.lower()) and i.name not in exclude
    ]
    baseline_words = {w for i in facts if i.role != "price" for w in re.findall(r"[a-z]+", i.name.lower())}
    readings = []
    for i in facts:
        words = set(re.findall(r"[a-z]+", i.name.lower()))
        if i.role == "price" and not (
            words & baseline_words or re.search(r"electric|tariff|kwh|power", i.name.lower() + i.unit.lower())
        ):
            continue
        readings.append(SpotReading(parameter=i.name, value=i.value, unit=i.unit))
    equipment = _equipment(record)
    tariff = _value(record, TARIFF_NAME, "kwh")
    return UnitBaseline(
        unit_name=f"Unit from {record.dpr_id}",
        sector=sector(record.cluster),
        cluster=record.cluster,
        equipment=[equipment] if equipment else [],
        spot_readings=readings,
        tariffs=[Tariff(utility="state discom", energy_rate_per_kwh=tariff)]
        if tariff and 1 < tariff < 30
        else [],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dprs", type=Path, default=Path("packages/data_pipeline/data/handover/dpr_records.jsonl")
    )
    parser.add_argument("--out", type=Path, default=Path("sample_data/units/test_cluster_units.jsonl"))
    parser.add_argument("--clusters", nargs="*", help="default: every cluster in the DPR file")
    args = parser.parse_args()
    by_cluster: dict[str, list[DPRRecord]] = defaultdict(list)
    for record in read_jsonl(args.dprs, DPRRecord):
        by_cluster[record.cluster].append(record)
    units = [build_unit(c, by_cluster[c]) for c in args.clusters or sorted(by_cluster)]
    write_jsonl(args.out, units)
    for u in units:
        tariff = [t.energy_rate_per_kwh for t in u.tariffs]
        print(f"{u.cluster}: {len(u.equipment)} equipment, {len(u.spot_readings)} readings, tariff {tariff}")


if __name__ == "__main__":
    main()
