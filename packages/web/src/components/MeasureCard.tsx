import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { CalcResult, Measure } from "../api";
import { formatOutput, humanize, money, num, span, tonnes, unitLabel, years } from "../format";
import { useCalculatorUnits } from "../units";
import { ConfidenceBadge } from "./Confidence";

interface Props {
  measure: Measure;
  index: number;
  /** The counted measure this one is an alternative to (same equipment), if any. */
  alternativeTo?: Measure;
}

function precedents(m: Measure): string | null {
  const r = m.precedent_range;
  if (!r) return null;
  const saved = span(r.annual_savings_min, r.annual_savings_max, money);
  const paid = span(r.payback_years_min, r.payback_years_max, years);
  const parts = [saved && `saved ${saved} a year`, paid && `paid back in ${paid}`].filter(Boolean);
  return parts.length ? `Similar projects ${parts.join(" and ")} (${r.cases} case${r.cases > 1 ? "s" : ""}).` : null;
}

export default function MeasureCard({ measure: m, index, alternativeTo }: Props) {
  const [open, setOpen] = useState(false);
  const indicative = m.confidence === "indicative";
  return (
    <article className="border-b border-rule">
      <button onClick={() => setOpen(!open)} className="w-full px-4 py-5 text-left hover:bg-paper sm:px-6" aria-expanded={open}>
        <div className="flex items-start gap-4">
          <span className="hidden w-6 pt-0.5 text-sm font-semibold sm:block">{String(index).padStart(2, "0")}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-col-reverse items-start gap-1.5 sm:flex-row sm:justify-between sm:gap-3">
              <h3 className="text-[16px] leading-snug font-semibold">{m.title}</h3>
              <ConfidenceBadge level={m.confidence} />
            </div>
            {m.equipment && <p className="mt-1 text-[13px]">On: {m.equipment}</p>}
            {alternativeTo && (
              <p className="mt-1 text-[13px]">
                Alternative to “{alternativeTo.title}” on the same equipment, so it isn't added to the total.
              </p>
            )}
            {indicative ? (
              <>
                {precedents(m) && <p className="mt-2 text-[14px]">{precedents(m)}</p>}
                <p className="mt-2 text-[14px]">
                  <span className="font-semibold">To cost it, I need: </span>
                  {m.missing_inputs.length ? m.missing_inputs.slice(0, 2).join("; ") : "more data from the plant"}
                </p>
              </>
            ) : (
              <dl className="mt-3 grid grid-cols-3 gap-3">
                <Num label="Saves" value={`${money(m.annual_savings_value)}/yr`} strong />
                <Num label="Costs" value={m.investment == null ? "Not priced" : money(m.investment)} />
                <Num label="Pays back in" value={years(m.payback_years)} />
              </dl>
            )}
          </div>
          <ChevronDown className={`mt-1 h-4 w-4 shrink-0 transition ${open ? "rotate-180" : ""}`} />
        </div>
      </button>
      {open && (
        <div className="space-y-6 px-4 pb-6 text-sm sm:px-6 sm:pl-16">
          <p className="leading-relaxed">{m.description}</p>
          {!indicative && (
            <p>
              <span className="font-semibold">CO₂ avoided: </span>
              {m.co2_savings_tonnes_per_year != null
                ? tonnes(m.co2_savings_tonnes_per_year)
                : "not calculated. The CO₂ calculator needs an emission factor for this fuel from a cited source, and none was found."}
            </p>
          )}
          {!indicative && precedents(m) && <p>{precedents(m)}</p>}
          {m.missing_inputs.length > 0 && (
            <Section title={indicative ? "Data that would let us cost it" : "Confirm on site"}>
              <ul className="list-disc space-y-1 pl-4">{m.missing_inputs.map((x) => <li key={x}>{x}</li>)}</ul>
            </Section>
          )}
          {m.calculation && (
            <Section title="How the saving was calculated">
              <CalcTrace calc={m.calculation} sources={m.input_sources} />
            </Section>
          )}
          {m.finance && (
            <Section title="Payback and returns">
              <CalcTrace calc={m.finance} sources={{}} />
            </Section>
          )}
          {m.cited_cases.length > 0 && (
            <Section title="Similar projects it draws on">
              <ul className="space-y-3">
                {m.cited_cases.map((c) => (
                  <li key={c.source_id}>
                    <p className="font-semibold">{c.source_document || c.source_id}</p>
                    <p className="mt-0.5 line-clamp-3 text-muted">{c.text}</p>
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </div>
      )}
    </article>
  );
}

function Num({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div>
      <dt className="text-xs">{label}</dt>
      <dd className={`mt-0.5 ${strong ? "text-[16px] font-semibold" : "text-[15px]"}`}>{value}</dd>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h4 className="mb-2 border-b border-rule pb-1.5 font-semibold">{title}</h4>
      {children}
    </section>
  );
}

// Where an input came from, in words: the plant's data is the strongest, a borrowed figure the weakest.
const SOURCE: Record<string, { label: string; cls: string }> = {
  unit: { label: "Your data", cls: "bg-ink text-paper" },
  run: { label: "Calculated", cls: "border border-ink" },
  derived: { label: "Calculated", cls: "border border-ink" },
  case: { label: "Similar plant", cls: "bg-est/15 text-est" },
  web: { label: "Web source", cls: "bg-est/15 text-est" },
  constant: { label: "Standard value", cls: "bg-rule text-ink" },
};

function SourceTag({ source }: { source?: string }) {
  if (!source) return null;
  const kind = source.split(":")[0];
  const s = SOURCE[kind] ?? { label: kind, cls: "bg-rule" };
  return (
    <span title={source} className={`px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap ${s.cls}`}>
      {s.label}
    </span>
  );
}

// Multi-stream calculators name units "s1 unit"; the stream's own unit (kg, kWh) is another input.
function value(v: unknown, rawUnit: string, inputs: Record<string, unknown>): string {
  if (typeof v !== "number") return String(v);
  const unit = rawUnit.replace(/\b(s\d) unit\b/g, (_, s) => String(inputs[`${s}_unit`] ?? "unit")).replace("/year", "/yr");
  if (unit === "₹") return money(v);
  if (unit.startsWith("₹/")) return `${Math.abs(v) >= 1000 ? money(v) : `₹${num(v, 2)}`}${unit.slice(1)}`;
  return `${num(v, 3)}${unit ? (unit === "%" ? "%" : ` ${unit}`) : ""}`;
}

export function CalcTrace({ calc, sources }: { calc: CalcResult; sources: Record<string, string> }) {
  const units = useCalculatorUnits()[calc.calculator_name] ?? {};
  const inputs = Object.entries(calc.inputs).filter(([, v]) => v != null);
  return (
    <div className="space-y-4">
      <table className="w-full text-left">
        <thead>
          <tr className="text-xs">
            <th className="py-1 font-normal">Input</th>
            <th className="py-1 text-right font-normal">Value</th>
            {Object.keys(sources).length > 0 && <th className="py-1 pl-4 font-normal">From</th>}
          </tr>
        </thead>
        <tbody>
          {inputs.map(([k, v]) => (
            <tr key={k} className="border-t border-rule align-top">
              <td className="py-1.5 pr-2">{humanize(k)}</td>
              <td className="py-1.5 text-right whitespace-nowrap">{value(v, unitLabel(units[k]), calc.inputs)}</td>
              {Object.keys(sources).length > 0 && <td className="py-1.5 pl-4"><SourceTag source={sources[k]} /></td>}
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="space-y-1 border-t border-ink pt-2">
        {Object.entries(calc.outputs).map(([k, v]) => (
          <div key={k} className="flex justify-between gap-4">
            <dt>{humanize(k)}</dt>
            <dd className="font-semibold whitespace-nowrap">{formatOutput(k, v)}</dd>
          </div>
        ))}
      </dl>
      <details>
        <summary className="cursor-pointer text-xs">Show the working</summary>
        <ol className="mt-2 space-y-1 bg-paper p-3 font-mono text-[11px] leading-relaxed text-muted">
          {calc.trace.map((t, i) => <li key={i}>{t}</li>)}
        </ol>
      </details>
    </div>
  );
}
