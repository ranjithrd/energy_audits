# Energy Audits

An AI assistant that drafts energy audits for small industrial units. A language-model agent decides which
measures to look at, and deterministic calculators produce every saving, cost and payback figure. Each
calculator input has to name its source, which code checks.

This repository holds the code, the structured records and the saved evaluation runs for the paper
*Energy Audits: A Tool-Calling Agent with Deterministic Calculators for Source-Traced Energy Auditing of
Small Industries*, by Ranjith R D, Omesh Sengar, Samarth S Nayak, Harshita Nagesh, Vischith Chandra Shetty
and Chethana R Murthy (RV College of Engineering, Bengaluru).

## Layout

| Folder | What it holds |
| --- | --- |
| `packages/contracts` | shared data types |
| `packages/shared` | file IO, language-model client, logging |
| `packages/data_pipeline` | extraction of project reports and cluster manuals, and the resulting records |
| `packages/calculators` | the 19 calculators |
| `packages/retrieval` | hybrid search over past projects |
| `packages/agent` | the audit agent and its API |
| `packages/web` | the web application |
| `packages/app` | a small Streamlit viewer |
| `packages/evaluation` | the three evaluation tasks, baselines, metrics and saved runs |
| `sample_data` | small fixtures for tests and demos |

## Setup

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). The web application also needs Node.js.

```bash
uv run python cli.py setup
uv run python cli.py build-index   # the search index, built locally
uv run python cli.py check         # lint and tests
uv run python cli.py web           # the web application, replaying saved audits
```

Live audits need an `OPENROUTER_API_KEY` in a `.env` file at the repository root. Start the web application
with `--live` to use it. The demo login is `admin` / `admin`. Run `uv run python cli.py --help` for every command.

## Data

`packages/data_pipeline/data/handover/` holds 277 detailed project report (DPR) records and 380
cluster-manual measures. The source documents are published by the Bureau of Energy Efficiency on
[SAMEEEKSHA](https://sameeeksha.org) and are not copied here.
`packages/data_pipeline/data/sameeeksha_dpr_links.json` lists their links, and this script downloads them:

```bash
python3 packages/data_pipeline/scripts/fetch_sameeeksha_dprs.py --dest /path/to/dprs
```

## Evaluation runs

All under `packages/evaluation/results/`.

| Result in the paper | Folder |
| --- | --- |
| Task 1, measure selection | `clusters/20261217-shortlist`, scored in `clusters/20261217-shortlist-rescored` |
| Task 2, arithmetic on 244 DPRs | `clusters/20261108-114027-baselines` and `clusters/rescored` |
| Task 2, arithmetic on 238 DPRs | `clusters/20261217-shortlist-rescored` |
| Task 3, spec, full, thin and price-shift modes (426 audits) | `dpr_audits/final` |
| Task 3, ask mode (183 audits) | `dpr_audits/journal-ask` |
| Ablation (400 audits) | `dpr_audits/journal-baseline`, `journal-no_retrieval`, `journal-free_inputs`, `journal-no_calculators` |

`dpr_audits/final` also holds a first set of 40 ask-mode audits. The paper reports the 183-DPR set instead.

These commands recompute results from the saved audits, with no model calls:

```bash
R=packages/evaluation/results

# Task 1, and Task 2 on 238 DPRs
uv run python cli.py evaluate --dprs packages/data_pipeline/data/handover/dpr_records.jsonl \
  --rescore $R/clusters/20261217-shortlist --baselines $R/clusters/20261108-114027-baselines

# Task 3
uv run python cli.py evaluate-dpr-audits --rescore $R/dpr_audits/final
uv run python cli.py evaluate-dpr-audits --rescore $R/dpr_audits/journal-ask

# Ablation
uv run python cli.py compare-dpr-runs --baseline full \
  --run full=$R/dpr_audits/journal-baseline \
  --run no_retrieval=$R/dpr_audits/journal-no_retrieval \
  --run free_inputs=$R/dpr_audits/journal-free_inputs \
  --run no_calculators=$R/dpr_audits/journal-no_calculators
```
