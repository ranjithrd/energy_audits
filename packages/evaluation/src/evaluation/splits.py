"""Leave-one-cluster-out folds. A whole cluster is held out at once because DPRs from
one cluster share a typical unit, tariffs and often a consultant, so a random split
would let a method copy a sibling report."""

from dataclasses import dataclass

from contracts import DPRRecord


@dataclass
class Fold:
    held_out: str
    train: list[DPRRecord]
    test: list[DPRRecord]


def loco_folds(records: list[DPRRecord], clusters: list[str]) -> list[Fold]:
    folds = []
    for cluster in clusters:
        test = [r for r in records if r.cluster == cluster]
        if test:
            folds.append(Fold(cluster, [r for r in records if r.cluster != cluster], test))
    return folds
