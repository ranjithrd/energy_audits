import { Measure } from "./api";

export interface Totals {
  savings: number;
  investment: number;
  payback: number | null;
  priced: number;
  co2: number;
  counted: Measure[];
  /** Quantified measures left out because a larger one already covers the same equipment type. */
  alternatives: Measure[];
  needData: Measure[];
}

// Two quantified measures in the same family usually act on the same equipment (two boiler upgrades),
// so adding both would double-count. Until the agent marks which equipment a measure acts on, count
// the larger one and show the other as an alternative.
/** The counted measure an alternative stands in for. */
export function alternativeTo(m: Measure, t: Totals): Measure | undefined {
  return t.counted.find((c) => (c.equipment || c.technology) === (m.equipment || m.technology));
}

export function totals(measures: Measure[]): Totals {
  const quantified = measures.filter((m) => m.confidence === "calculated" || m.confidence === "estimated");
  const best = new Map<string, Measure>();
  for (const m of quantified) {
    // The equipment the agent named, else the measure family (the evaluated agent doesn't name equipment).
    const key = m.equipment || m.technology;
    const cur = best.get(key);
    if (!cur || (m.annual_savings_value ?? 0) > (cur.annual_savings_value ?? 0)) best.set(key, m);
  }
  const counted = [...best.values()];
  const sum = (ms: Measure[], f: (m: Measure) => number | null) => ms.reduce((t, m) => t + (f(m) ?? 0), 0);
  // Payback over measures with both figures; one with no investment would make it look shorter.
  const financed = counted.filter((m) => m.investment && m.annual_savings_value);
  const financedSavings = sum(financed, (m) => m.annual_savings_value);
  return {
    savings: sum(counted, (m) => m.annual_savings_value),
    investment: sum(financed, (m) => m.investment),
    priced: financed.length,
    payback: financedSavings > 0 ? sum(financed, (m) => m.investment) / financedSavings : null,
    co2: sum(counted, (m) => m.co2_savings_tonnes_per_year),
    counted,
    alternatives: quantified.filter((m) => !counted.includes(m)),
    needData: measures.filter((m) => m.confidence === "indicative"),
  };
}
