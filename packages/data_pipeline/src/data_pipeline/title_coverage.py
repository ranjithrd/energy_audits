"""Free first estimate of calculator coverage from DPR titles alone, used to choose clusters
before paying for extraction. Rules run in order and the first match wins."""

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

RULES = [
    ("bill_based_checks", r"power factor|\\bpf\\b|capacitor"),
    ("compressed_air_vfd", r"compres"),
    ("pump_fan_affinity", r"\\bvfd\\b|variable frequency|blower speed|\\bpump\\b"),
    ("efficient_motor", r"motor"),
    ("boiler_combustion", r"boiler|excess air|flue gas|air pre.?heater|burner|economi[sz]er"),
    ("insulation_heat_loss", r"insulation"),
]


def family_for_title(title: str) -> str:
    lowered = title.lower()
    for family, pattern in RULES:
        if re.search(pattern, lowered):
            return family
    return "uncovered"


def main() -> None:
    records = json.loads(Path(sys.argv[1]).read_text())
    table: dict[str, Counter] = defaultdict(Counter)
    for record in records:
        table[record["cluster"]][family_for_title(record["text"])] += 1
    for cluster, counts in sorted(table.items(), key=lambda kv: kv[1]["uncovered"] / kv[1].total()):
        covered = counts.total() - counts["uncovered"]
        print(f"{cluster:46} {covered:2}/{counts.total():2}  {dict(counts)}")


if __name__ == "__main__":
    main()
