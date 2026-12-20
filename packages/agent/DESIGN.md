# Agent and retrieval design (v1)

The agent audits one `UnitBaseline` and returns an `AuditReport`. It is a tool-calling loop: the model
decides what to look up and what to calculate, but every number in the report comes from a calculator
call, and every measure cites the cases it is based on. Code enforces both rules; the prompt only
explains them.

## Retrieval (`packages/retrieval`)

- **Units of retrieval.** One chunk per DPR record and one per manual measure (657 chunks), not pages.
  A chunk is a whole precedent: title, existing → proposed system, key inputs with units, savings,
  investment, payback, the calculation, cluster, calculator family and source pages.
- **Search.** BM25 plus local embeddings (fastembed, `BAAI/bge-small-en-v1.5`), combined with
  reciprocal rank fusion. Filters: `exclude_cluster` (leave-one-cluster-out evaluation), and
  optionally the measure `family` and `source_type`.
- **Index.** Built once from `dpr_records.jsonl` and `manual_measures.jsonl` and cached to disk
  (`cli.py build-index`). Rebuilt only when the handover changes.

## Tools the model can call

Small and specific, so each call is cheap and the model is not handed raw documents to read.

| Tool | Returns |
|---|---|
| `search_cases(query, family?, top_k?)` | Compact case cards: id, title, cluster, family, savings, payback, 3-5 key inputs. The held-out cluster is always excluded by code. |
| `get_case(case_id)` | One case in full: all inputs with pages, the working, finance, flags. |
| `list_calculators()` | Every calculator's name, purpose and required inputs, one line each. |
| `get_calculator_schema(name)` | Full input schema for one calculator. |
| `run_calculator(name, inputs, input_sources)` | The `CalcResult`, or the validation error. `input_sources` maps each input to where it came from: `unit:<path>`, `run:<id>.<output>`, `derived:<formula>`, `case:<id>` or `constant:<what>` (see `sources.py`). |
| `research_web(question)` | Structured **web cases** from a separate research agent (see below), with ids `web:<n>`, citable like DPR cases. |
| `propose_measure(...)` | Records a measure: title, calculator family, the `run_calculator` call id whose outputs are its savings, an optional finance call id, cited case ids, and missing inputs. Rejected if it cites a calculation that was not run or a case that was not retrieved. |
| `finish()` | Ends the audit. |

The unit itself is in the first message, so there is no tool for it.

## Web research

Units outside the 19 SME clusters (a campus diesel generator, a hostel water heater) often have no close
DPR. For those the agent calls `research_web(question)`:

- A separate research agent runs the web search, reads the results and returns **web cases**:
  `{id, claim, figures: [{name, value, unit}], url, title, quote, reliability}`. Reliability is a short
  label (government or standard body, manufacturer data, peer-reviewed, trade press, blog). Raw pages
  never reach the main agent, which keeps its context small and its citations precise.
- Web cases are citable like DPR cases: `run_calculator` may source an input assumption from
  `case:web:<n>`, and the report cites the URL. A web figure is only ever an input; report numbers still
  come from calculators.
- SAMEEEKSHA and BEE domains are filtered out of web results, since the DPRs and manuals are already
  indexed with page citations.
- Web research is off in leave-one-cluster-out evaluation, where it could find the held-out cluster's own
  DPR online. It is on by default for real audits.
- The search provider is behind an interface; offline it is scripted like the LLM.

## Loop

1. System prompt: the job, the rules (no number unless a calculator returned it; prefer the unit's own
   data; any assumption borrowed from a case must cite it; list what is missing instead of guessing), and
   a short method (survey equipment and fuel use, search per opportunity, check inputs, calculate,
   finance, propose).
2. Up to `MAX_STEPS` model turns. Tool results go back as tool messages.
3. The report is assembled by code from the proposed measures: savings and payback are copied from the
   referenced `CalcResult`s, never from model text. Measures are ranked by annual savings.

## Offline development

`shared.llm.ScriptedLLMClient` replays a fixed list of model turns (tool calls), so the toolset, the loop,
the guards and the report assembly are all tested end to end without API spend. Live testing with Haiku
comes only after that works.

## Evaluation hooks

- `agent.core.audit(unit, exclude_cluster)` is unchanged.
- Measures carry `calculator_name`, so evaluation compares the agent's measures with the held-out
  cluster's DPRs by calculator family rather than by free-text technology.
- Test clusters: Alwar, Pali, Howrah galvanizing, Gujarat dairy and Jorhat tea, each with a
  `UnitBaseline` built from that cluster's DPR baseline figures.
