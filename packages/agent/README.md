# Agent

`audit(unit: UnitBaseline, exclude_cluster: str | None = None) -> AuditReport` in
[`src/agent/core.py`](src/agent/core.py), served over HTTP by [`src/agent/api.py`](src/agent/api.py).

The agent is a tool-calling loop. The model searches the BEE cases, reads the ones it needs, runs
calculators and proposes measures. **The model never writes a number into the report.** Every
calculator input carries a source (`unit:`, `run:`, `derived:`, `case:`, `constant:`) that code checks
or fills in itself, and each measure's figures are copied from the calculator runs it references. The
full design is in [DESIGN.md](DESIGN.md).

| File | What it does |
|---|---|
| `core.py` | the loop, and assembling the `AuditReport` from calculator runs |
| `tools.py` | the tools the model can call, and the guards on each |
| `sources.py` | resolves and checks the source of every calculator input |
| `prompt.py` | the system prompt and the first message describing the unit |
| `web.py` | the web research agent (off in leave-one-cluster-out evaluation) |
| `api.py` | FastAPI: `POST /audit`, `GET /health` |

## Running it

```bash
uv run python cli.py build-index   # once: the search index the agent queries (free, local)
uv run python cli.py agent         # FastAPI service; docs at http://127.0.0.1:8000/docs
```

| Variable | Default | |
|---|---|---|
| `OPENROUTER_API_KEY` | none (required for live audits) | read from `.env` at the repo root |
| `AGENT_MODEL` | `anthropic/claude-haiku-5.5` | any OpenRouter model with tool calling |

## Tests

```bash
uv run python cli.py test --package agent
```

`tests/test_agent_offline.py` drives the whole loop with a scripted model, so it is free and runs in CI.
`tests/test_api.py::test_audit_runs_end_to_end_on_sample_unit` makes a real, paid audit of
`sample_data/unit_baseline_sample.json` and runs only with `AGENT_LIVE_TEST=1` set.
