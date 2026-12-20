"""Metrics computed over a set of (predicted, actual) DPRRecord pairs."""

import math
import random
from collections.abc import Callable
from statistics import fmean

from contracts import DPRRecord


def savings_percent_error(predicted: DPRRecord, actual: DPRRecord) -> float | None:
    if (
        predicted.annual_savings_value is None
        or actual.annual_savings_value is None
        or actual.annual_savings_value == 0
    ):
        return None
    error = abs(predicted.annual_savings_value - actual.annual_savings_value)
    return error / abs(actual.annual_savings_value)


def technology_match_rate(predictions: list[DPRRecord], actuals: list[DPRRecord]) -> float:
    if not predictions:
        return 0.0
    matches = sum(1 for p, a in zip(predictions, actuals, strict=True) if p.technology == a.technology)
    return matches / len(predictions)


def recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float | None:
    if not relevant:
        return None
    return len(set(ranked[:k]) & relevant) / len(relevant)


def precision_at_k(ranked: list[str], relevant: set[str], k: int) -> float | None:
    top = list(dict.fromkeys(ranked))[:k]
    if not top:
        return None
    return len(set(top) & relevant) / len(top)


def normalised_recall_at_k(ranked: list[str], relevant: set[str], k: int) -> float | None:
    """Hits in top k ÷ min(k, |relevant|), averaged per cluster; not recall ÷ ceiling.
    Duplicates are dropped before the cut, so a repeated proposal doesn't waste a slot."""
    if not relevant:
        return None
    hits = len(set(list(dict.fromkeys(ranked))[:k]) & relevant)
    return hits / min(k, len(relevant))


capped_recall_at_k = normalised_recall_at_k  # PR #7's name


def r_precision(ranked: list[str], relevant: set[str]) -> float | None:
    """Recall at a cutoff equal to the number of relevant families, so a perfect ranking scores 1.0 on
    every cluster, however many measures its DPRs cover (recall@3 caps a 5-family cluster at 0.6)."""
    if not relevant:
        return None
    return len(set(list(dict.fromkeys(ranked))[: len(relevant)]) & relevant) / len(relevant)


def oracle_recall_at_k(relevant: set[str], k: int) -> float | None:
    """The best recall@k any ranking can reach on one cluster: min(k, |relevant|) / |relevant|."""
    if not relevant:
        return None
    return min(k, len(relevant)) / len(relevant)


def tail_recall_at_k(ranked: list[str], relevant: set[str], common: set[str], k: int) -> float | None:
    """Recall on the technologies outside the training top-k, where popularity can't score."""
    return recall_at_k(ranked, relevant - common, k)


def payback_class(years: float | None) -> str | None:
    # SME owners decide on payback buckets, not decimals (Anderson & Newell 2004).
    if years is None:
        return None
    if years < 1:
        return "<1 yr"
    if years < 2:
        return "1-2 yr"
    if years < 3:
        return "2-3 yr"
    return ">3 yr"


def relative_error(pred: float | None, actual: float | None) -> float | None:
    if pred is None or actual is None or actual == 0:
        return None
    return abs(pred - actual) / abs(actual)


def share_within(errors: list[float | None], tol: float) -> float | None:
    """None errors count as misses, so a method can't score by abstaining."""
    if not errors:
        return None
    return sum(1 for e in errors if e is not None and e <= tol) / len(errors)


def mape(errors: list[float | None]) -> float | None:
    known = [e for e in errors if e is not None]
    return fmean(known) if known else None


def agreement(pred_labels: list[str | None], actual_labels: list[str | None]) -> float | None:
    pairs = [(p, a) for p, a in zip(pred_labels, actual_labels, strict=True) if a is not None]
    if not pairs:
        return None
    return sum(1 for p, a in pairs if p == a) / len(pairs)


def coverage(values: list) -> float | None:
    if not values:
        return None
    return sum(1 for v in values if v is not None) / len(values)


def bootstrap_ci(
    values: list[float],
    statistic: Callable[[list[float]], float] = fmean,
    n_resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> tuple[float, float] | None:
    """Percentile bootstrap; seeded so reported intervals are reproducible."""
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    stats = sorted(statistic(rng.choices(values, k=len(values))) for _ in range(n_resamples))
    tail = (1 - confidence) / 2
    return stats[int(tail * (n_resamples - 1))], stats[int((1 - tail) * (n_resamples - 1))]


def paired_bootstrap(
    a: list[float], b: list[float], n_resamples: int = 2000, seed: int = 0
) -> tuple[float, float, float, float] | None:
    """Method a minus method b over the same folds: (mean difference, 95% CI low, CI high, two-sided p).
    Pairing by fold matters with only ~19 clusters: fold difficulty varies far more than methods do,
    so unpaired CIs overlap even when one method wins on every fold."""
    if len(a) != len(b):
        raise ValueError("paired_bootstrap needs one score per fold from each method")
    if len(a) < 2:
        return None
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    rng = random.Random(seed)
    means = sorted(fmean(rng.choices(diffs, k=len(diffs))) for _ in range(n_resamples))
    low, high = means[int(0.025 * (n_resamples - 1))], means[int(0.975 * (n_resamples - 1))]
    at_or_below = sum(1 for m in means if m <= 0) / n_resamples
    at_or_above = sum(1 for m in means if m >= 0) / n_resamples
    return fmean(diffs), low, high, min(1.0, 2 * min(at_or_below, at_or_above))


def sign_flip_p(a: list[float], b: list[float], n_resamples: int = 20000, seed: int = 0) -> float | None:
    """Two-sided paired permutation test on the mean difference (randomly flipping each fold's sign).
    Exact enumeration up to 16 folds, seeded Monte Carlo above; no normality assumption, which matters
    with ~19 clusters. Zero differences carry no information and are dropped, as in Wilcoxon."""
    diffs = [x - y for x, y in zip(a, b, strict=True) if x != y]
    if len(a) != len(b):
        raise ValueError("sign_flip_p needs one score per fold from each method")
    if not diffs:
        return 1.0
    observed = abs(sum(diffs))
    n = len(diffs)
    if n <= 16:
        total = 1 << n
        extreme = sum(
            1
            for mask in range(total)
            if abs(sum(d if (mask >> i) & 1 else -d for i, d in enumerate(diffs))) >= observed - 1e-12
        )
        return extreme / total
    rng = random.Random(seed)
    extreme = sum(
        1
        for _ in range(n_resamples)
        if abs(sum(d if rng.random() < 0.5 else -d for d in diffs)) >= observed - 1e-12
    )
    return (extreme + 1) / (n_resamples + 1)


def holm(p_values: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni adjusted p-values, for comparing several methods against one baseline."""
    ordered = sorted(p_values, key=p_values.get)
    adjusted, running = {}, 0.0
    for rank, name in enumerate(ordered):
        running = max(running, min(1.0, (len(ordered) - rank) * p_values[name]))
        adjusted[name] = running
    return adjusted


def wilson_interval(successes: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    """95% Wilson score interval for a proportion; sound at 0 or n successes, unlike the normal one."""
    if n == 0:
        return None
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def mcnemar_p(a: list[bool], b: list[bool]) -> float:
    """Exact two-sided McNemar test on paired outcomes (the same DPRs under two systems): a binomial test on
    the pairs where exactly one system succeeded. The pairs where both agree carry no information."""
    if len(a) != len(b):
        raise ValueError("mcnemar_p needs one outcome per DPR from each system")
    only_a = sum(1 for x, y in zip(a, b, strict=True) if x and not y)
    only_b = sum(1 for x, y in zip(a, b, strict=True) if y and not x)
    n = only_a + only_b
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2**n
    return min(1.0, 2 * tail)
