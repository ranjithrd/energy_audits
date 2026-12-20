// Every number the user sees goes through here, so money and units read the same everywhere.

/** Rupees in the units Indian audits use: plain below a lakh, then lakh, then crore. */
export function money(v: number | null | undefined): string {
  if (v == null) return "—";
  const a = Math.abs(v);
  const sign = v < 0 ? "−" : "";
  if (a >= 1e7) return `${sign}₹${(a / 1e7).toLocaleString("en-IN", { maximumFractionDigits: 2 })} crore`;
  if (a >= 1e5) return `${sign}₹${(a / 1e5).toLocaleString("en-IN", { maximumFractionDigits: 2 })} lakh`;
  return `${sign}₹${a.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

export const num = (v: number, digits = 2) => v.toLocaleString("en-IN", { maximumFractionDigits: digits });

export const years = (v: number | null | undefined) =>
  v == null ? "—" : v < 1 ? `${Math.round(v * 12)} months` : `${num(v, 1)} years`;

export const tonnes = (v: number | null | undefined) => (v == null ? "—" : `${num(v, 1)} t CO₂/yr`);

/** Calculator schema units ("currency_per_kWh", "hours") as people write them. */
export function unitLabel(unit: string | undefined): string {
  if (!unit) return "";
  return unit
    .replaceAll("currency", "₹")
    .replaceAll("_per_", "/")
    .replace(/^hours$/, "h")
    .replace(/^hours\/year$/, "h/yr")
    .replaceAll("_", " ");
}

/** Calculator outputs carry no units in the schema; their names say what they are. */
export function formatOutput(name: string, v: number): string {
  if (name === "payback_years") return years(v);
  if (name === "irr") return `${num(v * 100, 1)}%`;
  if (name === "npv") return money(v);
  if (name.includes("co2")) return tonnes(v);
  if (name.endsWith("_kwh")) return `${num(v, 0)} kWh/yr`;
  if (name.includes("cost") || name === "annual_savings" || name.includes("value")) return `${money(v)}/yr`;
  if (name.endsWith("_kcal")) return `${num(v, 0)} kcal${name.startsWith("annual") ? "/yr" : ""}`;
  if (name.endsWith("_kw")) return `${num(v, 1)} kW`;
  if (name.endsWith("_pct")) return `${num(v, 1)}%`;
  return name.startsWith("annual") ? `${num(v, 1)} per year` : num(v);
}

const ACRONYMS: Record<string, string> = { npv: "NPV", irr: "IRR", co2: "CO₂", kwh: "kWh" };

/** A field name as words. Trailing unit tokens are dropped: the value beside it carries the unit. */
export const humanize = (name: string) => {
  const s = name
    .replace(/_(pct|kw|kwh|kcal|c|kg|hp|tph|lpd|per_kwh|per_hr|per_year)$/, "")
    .split("_")
    .map((w) => ACRONYMS[w] ?? w)
    .join(" ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

/** "₹1.2 lakh–₹3.4 lakh", or one figure when both ends match. */
export function span(min: number | null, max: number | null, f: (v: number) => string): string | null {
  if (min == null && max == null) return null;
  if (min == null || max == null || f(min) === f(max)) return f((min ?? max)!);
  return `${f(min)}–${f(max)}`;
}
