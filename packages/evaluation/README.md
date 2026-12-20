# Evaluation

Answers the paper's question: **how close does our system get to what the BEE expert
recommended in real DPRs, compared with simpler methods?**

```bash
uv run python cli.py evaluate --out results/          # sample DPRs + sample units
uv run python cli.py evaluate --dprs <file> --units <file> --k 3
uv run python cli.py test --package evaluation
```

It prints one table per task plus notes, and with `--out` writes `results.json`,
`results.md` and `task1.csv`–`task3.csv`. The runs behind the paper are in [`results/`](results); the main README lists them.

## Leave-one-cluster-out (LOCO)

DPRs from one industrial cluster (Pali, Alwar, …) share the same typical unit, tariffs
and often the same consultant. With a random split a method could just copy a sibling
report and look clever. So we **hold out a whole cluster at a time**: methods learn
from every other cluster and are tested on the held-out one. N clusters give N folds;
a cluster with no DPRs is skipped. Scores are averaged over folds, with a bootstrap
95% confidence interval on recall.

## The three tasks

| Task | Question | Method gets | Compared against |
|---|---|---|---|
| 1 | **Which** measures? | The held-out cluster's typical unit | The set of technologies in that cluster's DPRs |
| 2 | **How much**? | Each DPR's own `baseline_fields`, formula, investment | The DPR's savings and payback |
| 3 | **End to end** | The unit, via `agent.core.audit(unit, exclude_cluster=…)`; every Task 1 method is scored too, on each fold whose cluster has a unit | Both of the above |

Task 2 hands every method the DPR's own inputs, so any error is in the arithmetic,
not in choosing the measure.

## Metrics (`metrics.py`)

| Metric | Plain meaning |
|---|---|
| recall@k | Of the measures the expert chose, the share in our top k (k = 3). The main Task 1 score |
| precision@k | Of our top k (duplicates removed), the share the expert also chose |
| tail_recall@k | Recall ignoring the k most common training technologies; popularity alone can't score here |
| payback_class | Buckets `<1`, `1-2`, `2-3`, `>3` years. SME owners decide on buckets (median accepted payback ≈ 1.2 yr, Anderson & Newell 2004), so bucket agreement is the main Task 2 score |
| relative_error | \|predicted − expert\| / \|expert\| |
| within_10pct / within_25pct | Share of cases within that error. **A missing answer counts as a miss**, so a method can't score by abstaining |
| mape | Mean relative error over the answers given |
| coverage | Share of cases where the method produced a number |
| agreement | Share of payback buckets matching the expert's |
| unsupported_claim_rate | Pipeline only: of the measures that state a savings number, the share with no calculator result behind it (pooled over folds; measures with no number aren't counted). **Should be 0**; anything else means the LLM invented a number |
| bootstrap CI | Resample the per-fold scores 2000 times (seeded, so reproducible) and take the middle 95% |

## Baselines (`baselines.py`)

Non-LLM baselines never calculate. For each technology they copy a **prototype**: the
median numbers of the training DPRs for that technology.

| Baseline | What it does | Why it's in the paper |
|---|---|---|
| most_popular | Ranks technologies by how often they appear in training DPRs | Fan et al. (2026): a trained recommender only tied this |
| nearest_cluster_copy | Copies the training cluster whose technologies best overlap the unit's equipment (Jaccard) | What an auditor reusing an old report does |
| trained_classifier | Counts which technologies clusters with each kind of equipment got (Laplace-smoothed), plus a bonus for owned equipment and a popularity prior | Curcio (2026): a trained model beat every LLM at picking measures |
| closed_book_llm | Asks the LLM for measures with no retrieved cases, choosing from the fixed technology vocabulary | Shows what retrieval adds |
| llm_arithmetic | The LLM also states savings/investment/payback itself | Shows what the calculators add |
| copy_median_savings (Task 2) | The median savings of the same technology elsewhere | The "no calculation" floor |

The LLM baselines choose from the **full fixed vocabulary** (every technology the
calculator registry covers, `profiles.TECHNOLOGY_CALCULATORS`), not just the training
fold's technologies: an LLM brings its own knowledge, so it is allowed to name a
technology the other clusters never used.

LLM replies are parsed defensively: first `[...]` list only, invalid JSON → nothing,
only allowed technologies, only real numbers.

`profiles.py` maps equipment types to technologies (`compressor`/`air_compressor` →
`compressed_air`; everything else keeps its name). Extend it only when the data
pipeline's real vocabulary is known.

## Memorisation probe (`memorisation_probe.py`)

LLMs may have read BEE DPRs during training. `perturb_case` multiplies every quantity in
a retrieved case by e.g. 1.2 (Indian grouping like `1,38,000` handled; years like 2018
left alone; numbers with a unit attached like `45kW` scaled; digits that are part of a
name like `CO2`, `O2`, `IE3` left alone). `probe_sensitivity` then checks whether the
output's savings, investment or payback moved by more than 1%. **True is good**: the
system reasoned from the case it was given rather than reciting a remembered report.

## Design choices

- **Prototype payback is the median of the DPRs' paybacks**, not median investment ÷
  median savings, so a prototype's three numbers needn't be consistent with each other.
- **The trained classifier's only features are the unit's equipment technologies.**
  Sector, operating hours and tariff are unused; co-occurrence is counted per cluster;
  features never seen in training are ignored.
- **A method that errors on a fold scores that fold as an
  empty answer**, i.e. 0 recall, rather than being left out of the average. Failing is
  not allowed to hide.
## Files

| File | Purpose |
|---|---|
| `splits.py` | LOCO folds |
| `metrics.py` | Pure scoring functions |
| `profiles.py` | Equipment type → technology |
| `baselines.py` | The comparison methods |
| `harness.py` | Runs every method over every fold, all three tasks |
| `memorisation_probe.py` | Perturb a case, check the output reacts |
| `report.py` | Markdown / JSON / CSV output |
| `evaluate.py` | CLI entry point (`cli.py evaluate`) |
| `tests/loco_fixtures.py` | Shared 3-cluster test data |
| `../../sample_data/units/sample_units.jsonl` | One typical unit per sample cluster. Pali is the repo's `unit_baseline_sample.json` (Shree Oil Mill); the other four are made up and marked "(sample)" |
