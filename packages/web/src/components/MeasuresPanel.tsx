import { Measure, Status } from "../api";
import { money, tonnes, years } from "../format";
import { alternativeTo, totals } from "../totals";
import { CONFIDENCE } from "./Confidence";
import MeasureCard from "./MeasureCard";

export default function MeasuresPanel({ measures, status }: { measures: Measure[]; status: Status }) {
  const t = totals(measures);
  const done = status === "done";
  const ordered = [...t.counted, ...t.alternatives, ...t.needData].sort(
    (a, b) => rank(a, t.alternatives) - rank(b, t.alternatives) || (b.annual_savings_value ?? 0) - (a.annual_savings_value ?? 0),
  );

  return (
    <aside className="flex min-h-0 flex-1 flex-col bg-white">
      <div className="shrink-0 border-b border-ink px-6 pt-6 pb-5">
        <p className="text-sm font-semibold">{done ? "Potential savings" : status === "new" ? "Measures and savings" : "Savings found so far"}</p>
        {t.counted.length ? (
          <>
            <p className="mt-1 text-4xl font-semibold tracking-tight">
              {money(t.savings)}
              <span className="ml-1.5 text-xl font-normal">a year</span>
            </p>
            <div className="mt-4 grid grid-cols-3 gap-4 border-t border-rule pt-3">
              <Figure
                label="Investment"
                value={t.investment ? money(t.investment) : "Not priced"}
                note={t.investment && t.priced < t.counted.length ? `for ${t.priced} of ${t.counted.length} measures` : undefined}
              />
              <Figure label="Pays back in" value={years(t.payback)} note={t.investment && t.priced < t.counted.length ? "for the priced ones" : undefined} />
              <Figure label="CO₂ avoided" value={t.co2 ? tonnes(t.co2) : "—"} />
            </div>
            {(t.alternatives.length > 0 || t.needData.length > 0) && <p className="mt-3 text-[13px] leading-snug">
              Adds up {t.counted.length} costed measure{t.counted.length > 1 ? "s" : ""}.
              {t.alternatives.length > 0 && ` ${t.alternatives.length} alternative${t.alternatives.length > 1 ? "s" : ""} for the same equipment not added twice.`}
              {t.needData.length > 0 && ` ${t.needData.length} more need data before they can be costed.`}
            </p>}
          </>
        ) : (
          <p className="mt-1 text-[15px]">
            {status === "running" || status === "waiting"
              ? "Measures will appear here as the assistant works them out."
              : measures.length
                ? "None of the measures can be costed yet; each says what data it needs."
                : "Each measure the assistant finds appears here with its savings, cost and payback, and how they were worked out."}
          </p>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {ordered.map((m, i) => (
          <MeasureCard key={m.title} measure={m} index={i + 1} alternativeTo={t.alternatives.includes(m) ? alternativeTo(m, t) : undefined} />
        ))}
        {measures.length > 0 && <Legend />}
      </div>
    </aside>
  );
}

const rank = (m: Measure, alternatives: Measure[]) =>
  m.confidence === "indicative" ? 2 : alternatives.includes(m) ? 1 : 0;

function Figure({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div>
      <p className="text-xs">{label}</p>
      <p className="mt-0.5 text-[15px] font-semibold">{value}</p>
      {note && <p className="text-xs">{note}</p>}
    </div>
  );
}

function Legend() {
  return (
    <dl className="space-y-1.5 px-6 py-5 text-xs text-muted">
      {Object.values(CONFIDENCE).map((c) => (
        <div key={c.label} className="flex gap-2">
          <dt className="w-24 shrink-0 font-semibold">{c.label}</dt>
          <dd>{c.meaning}</dd>
        </div>
      ))}
    </dl>
  );
}
