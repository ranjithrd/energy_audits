from statistics import fmean

import pytest
from evaluation.metrics import (
    agreement,
    bootstrap_ci,
    coverage,
    mape,
    payback_class,
    precision_at_k,
    recall_at_k,
    relative_error,
    share_within,
    tail_recall_at_k,
)


def test_recall_at_k():
    assert recall_at_k(["motor", "boiler", "pump"], {"motor", "insulation"}, 3) == 0.5
    assert recall_at_k(["pump", "boiler", "motor"], {"motor"}, 2) == 0.0
    assert recall_at_k(["motor"], set(), 3) is None


def test_precision_at_k_deduplicates_first():
    assert precision_at_k(["motor", "motor", "boiler"], {"motor"}, 2) == 0.5
    assert precision_at_k([], {"motor"}, 3) is None


def test_tail_recall_ignores_common_technologies():
    assert tail_recall_at_k(["motor", "pump"], {"motor", "pump"}, {"motor"}, 3) == 1.0
    assert tail_recall_at_k(["motor"], {"motor"}, {"motor"}, 3) is None


def test_payback_class_edges():
    got = [payback_class(y) for y in (0.4, 1.0, 2.6, 3.0, 7.0, None)]
    assert got == ["<1 yr", "1-2 yr", "2-3 yr", ">3 yr", ">3 yr", None]


def test_relative_error():
    assert relative_error(110, 100) == pytest.approx(0.1)
    assert relative_error(None, 100) is None
    assert relative_error(1, None) is None
    assert relative_error(1, 0) is None


def test_share_within_counts_none_as_miss_and_mape_skips_it():
    errors = [0.05, 0.3, None]
    assert share_within(errors, 0.10) == pytest.approx(1 / 3)
    assert mape(errors) == pytest.approx(0.175)
    assert share_within([], 0.1) is None
    assert mape([None]) is None


def test_agreement_skips_missing_actuals_and_misses_missing_predictions():
    assert agreement(["a", None, "b"], ["a", "b", None]) == 0.5
    assert agreement(["a"], [None]) is None


def test_coverage():
    assert coverage([1.0, None, 2.0, None]) == 0.5
    assert coverage([]) is None


def test_bootstrap_ci_reproducible_and_brackets_mean():
    values = [0.0, 0.5, 1.0, 1.0, 0.25]
    ci = bootstrap_ci(values)
    assert ci == bootstrap_ci(values)
    assert ci[0] <= fmean(values) <= ci[1]
    assert bootstrap_ci([1.0]) is None


def test_capped_recall_reaches_one_when_expert_chose_more_than_k():
    from evaluation.metrics import capped_recall_at_k

    relevant = {"motor", "boiler", "pump", "vfd"}
    assert capped_recall_at_k(["motor", "boiler"], relevant, 2) == 1.0
    assert recall_at_k(["motor", "boiler"], relevant, 2) == 0.5
    assert capped_recall_at_k(["motor", "lighting", "pump"], relevant, 2) == 0.5
    # Duplicates are dropped before the cut, so a repeated proposal doesn't waste a slot.
    assert capped_recall_at_k(["motor", "motor", "pump"], relevant, 2) == 1.0
    assert capped_recall_at_k(["motor"], set(), 3) is None


def test_normalised_recall_is_capped_recall_and_divides_by_min_k_relevant():
    from evaluation.metrics import capped_recall_at_k, normalised_recall_at_k

    assert capped_recall_at_k is normalised_recall_at_k
    assert normalised_recall_at_k(["motor"], set(), 3) is None
    # |relevant| < k: same as plain recall.
    assert normalised_recall_at_k(["motor", "pump", "vfd"], {"motor", "boiler"}, 3) == 0.5
    # |relevant| > k: out of k, not |relevant|.
    many = {"motor", "pump", "a", "b", "c"}
    assert normalised_recall_at_k(["motor", "pump", "x"], many, 3) == pytest.approx(2 / 3)
    assert normalised_recall_at_k(["motor", "motor", "pump"], {"motor", "pump", "a", "b"}, 2) == 1.0


def test_oracle_recall_is_the_per_cluster_ceiling():
    from evaluation.metrics import oracle_recall_at_k

    assert oracle_recall_at_k(set(), 3) is None
    assert oracle_recall_at_k({"motor", "pump"}, 3) == 1.0
    assert oracle_recall_at_k({"motor", "pump", "a", "b"}, 3) == 0.75
    relevant = {"motor", "pump", "a", "b", "c", "d"}
    assert oracle_recall_at_k(relevant, 3) == recall_at_k(sorted(relevant), relevant, 3)


def test_paired_bootstrap_detects_a_consistent_win_and_not_a_tie():
    from evaluation.metrics import paired_bootstrap

    better = [0.5, 0.6, 0.3, 0.9, 0.4, 0.7]
    worse = [b - 0.1 for b in better]
    diff, low, high, p = paired_bootstrap(better, worse)
    assert diff == pytest.approx(0.1) and low == pytest.approx(0.1) and high == pytest.approx(0.1)
    assert p == 0.0
    assert paired_bootstrap(better, better)[3] == 1.0
    assert paired_bootstrap([0.5], [0.4]) is None
    with pytest.raises(ValueError):
        paired_bootstrap([0.5, 0.4], [0.4])


def test_sign_flip_is_exact_and_holm_is_monotone():
    from evaluation.metrics import holm, sign_flip_p

    # Five folds all won by the same margin: only the all-positive and all-negative flips are as extreme.
    assert sign_flip_p([1, 1, 1, 1, 1], [0, 0, 0, 0, 0]) == pytest.approx(2 / 32)
    assert sign_flip_p([0.5, 0.4], [0.5, 0.4]) == 1.0
    many = sign_flip_p([1.0] * 20, [0.0] * 20)
    assert many < 0.001
    adjusted = holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adjusted == {"a": 0.03, "c": 0.06, "b": 0.06}


def test_r_precision_cuts_at_the_number_of_relevant_families():
    from evaluation.metrics import r_precision

    relevant = {"a", "b", "c", "d", "e"}
    assert r_precision(["a", "b", "c", "d", "e", "x"], relevant) == 1.0  # recall@3 would cap this at 0.6
    assert r_precision(["a", "x", "a", "b", "y", "c"], relevant) == 0.6  # duplicates don't use a slot
    assert r_precision(["a"], set()) is None
