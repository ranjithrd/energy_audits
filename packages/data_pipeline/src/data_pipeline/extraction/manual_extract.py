from data_pipeline.extraction.extract import EVIDENCE_RULES

MANUAL_PROMPT = (
    """You extract data from one Indian BEE-SME cluster manual ("Manual on Energy Conservation
Measures in ... cluster") or cluster profile. It describes many energy saving measures for a cluster.
"""
    + EVIDENCE_RULES
    + """Keys:
- cluster, manual_title: plain strings.
- cluster_facts: cluster-level facts a measure or benchmark depends on: number of units, production,
  energy consumption, specific energy consumption, electricity tariff, fuel prices and calorific
  values, operating hours and days. Each is EVIDENCE plus "name" (snake_case) and "role": baseline,
  operating, price or other. For a range, value is the low end and "value_max" the high end.
- measures: one object for EVERY distinct energy saving measure or proposal the document quantifies or
  recommends, from the measure chapters and from any summary table (one object per measure, merging
  the chapter and the summary row of the same measure). Each:
  {title, technology (short snake_case), energy_source, existing_system, proposed_system,
   scope: "per_unit" when the figures are for one typical unit, "cluster" when they are totals over
   several units, "unknown" when the document does not say,
   units_covered: number of units a cluster total covers, if stated, else null,
   annual_savings, investment, payback, annual_energy_savings: EVIDENCE. payback unit is "months" or
   "years" as printed. annual_energy_savings is a yearly physical quantity, else null.
   parameters: every technical or operating input the measure's saving depends on (rating, load,
   efficiency, hours, quantity, price), as in cluster_facts,
   calculation_steps: the document's working, if any, one object per step: {"output": snake_case name,
   "expression": Python arithmetic using only parameter names, earlier outputs, numbers and
   + - * / ** ( ), "stated_result": the result printed, "unit": string, "page": integer,
   "report_text": the line as printed}. Copy the arithmetic even when it does not give the printed
   result. Empty when the document gives no working.
   in_summary_table: true if the measure appears in a summary table of savings, cost and payback,
   pages: every page describing the measure}.
  A measure the document only names, with no figures, still gets an object with null figures.
- total_savings, total_investment: EVIDENCE for the document's stated total over all measures, else null.
- conflicts: every figure stated with DIFFERENT values in different places (a measure's chapter against
  its summary row, after converting units and ignoring rounding). Each is
  {"field": name, "values": [{"value", "unit", "page", "quote"}, ...]}.

Never guess, repair or reconcile a value. Report contradictions in conflicts."""
)
