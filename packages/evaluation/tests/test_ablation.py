from evaluation.ablation import compare
from evaluation.dpr_audits import DprAuditResult
from evaluation.metrics import mcnemar_p, wilson_interval


def _result(dpr: str, error: float | None, mode: str = "spec") -> DprAuditResult:
    return DprAuditResult(
        dpr_id=dpr,
        mode=mode,
        family="vfd",
        dpr_savings=100.0,
        found=True,
        quantified=error is not None,
        agent_savings=None if error is None else 100.0 * (1 + error),
        relative_error=error,
        measures=1,
        unsupported=0,
        seconds=1.0,
    )


def test_wilson_interval_matches_the_papers_spec_mode_interval():
    low, high = wilson_interval(132, 183)
    assert (round(low * 100), round(high * 100)) == (65, 78)
    assert wilson_interval(0, 40)[0] == 0.0


def test_mcnemar_uses_only_the_dprs_where_the_systems_disagree():
    assert mcnemar_p([True] * 10, [True] * 10) == 1.0
    # 6 discordant pairs, all one way: 2 * 0.5**6.
    assert abs(mcnemar_p([True] * 6 + [False] * 4, [False] * 6 + [False] * 4) - 2 * 0.5**6) < 1e-12


def test_compare_keeps_only_dprs_every_run_has_and_pairs_them():
    baseline = [_result("a", 0.0), _result("b", 0.05), _result("c", 0.5), _result("extra", 0.0)]
    ablated = [_result("a", 0.5), _result("b", None), _result("c", 0.5)]
    table = compare({"full": baseline, "no_calculators": ablated}, baseline="full")
    assert "### spec: 3 DPRs in every run" in table
    row = next(line for line in table.splitlines() if line.startswith("| no_calculators"))
    assert "| 0 / 2 |" in row and "0.500" in row
