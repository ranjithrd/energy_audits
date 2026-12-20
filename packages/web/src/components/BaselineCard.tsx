import { AlertTriangle, ArrowRight } from "lucide-react";
import { num } from "../format";

interface Props {
  unit: Record<string, any>;
  critical?: string[];
  helpful?: string[];
  unverified?: string[];
  /** Set on the latest draft while it waits for the user: shows the start button. */
  onStart?: () => void;
}

// "What I have about your plant": the baseline the audit runs on, shown back to the user. A draft
// read from their own data also says what is missing and lets them start or correct it.
export default function BaselineCard({ unit, critical = [], helpful = [], unverified = [], onStart }: Props) {
  const equipment: any[] = unit.equipment ?? [];
  const tariffs: any[] = unit.tariffs ?? [];
  const readings: any[] = unit.spot_readings ?? [];
  const bills: any[] = unit.energy_bills ?? [];
  return (
    <div className="my-3 border border-ink bg-white">
      <div className="border-b border-ink px-5 py-3">
        <p className="font-semibold">What I have about your plant</p>
        {unit.sector && (
          <p className="mt-0.5 text-sm">
            Industry: {unit.sector.charAt(0).toUpperCase() + unit.sector.slice(1).replaceAll("_", " ")}
            {unit.cluster ? ` · ${unit.cluster.replaceAll("-", " ")}` : ""}
          </p>
        )}
      </div>

      {equipment.length > 0 && (
        <table className="w-full text-sm">
          <thead>
            <tr className="text-xs">
              <th className="px-5 pt-3 pb-1 text-left font-normal">Equipment</th>
              <th className="pt-3 pb-1 text-right font-normal">Rating</th>
              <th className="px-5 pt-3 pb-1 text-right font-normal">Runs</th>
            </tr>
          </thead>
          <tbody>
            {equipment.map((e, i) => (
              <tr key={i} className="border-t border-rule">
                <td className="px-5 py-1.5">{e.quantity > 1 ? `${e.quantity} × ` : ""}{e.name}</td>
                <td className="py-1.5 text-right whitespace-nowrap">
                  {e.nameplate_kw != null ? `${num(e.nameplate_kw)} kW` : e.nameplate_capacity != null ? `${num(e.nameplate_capacity)} ${e.capacity_unit ?? ""}` : "—"}
                </td>
                <td className="px-5 py-1.5 text-right whitespace-nowrap">
                  {e.operating_hours_per_year != null ? `${num(e.operating_hours_per_year, 0)} h/yr` : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <dl className="grid grid-cols-1 gap-x-6 gap-y-1 border-t border-rule px-5 py-3 text-sm sm:grid-cols-2">
        <Fact label="Electricity price" value={tariffs.find((t) => t.energy_rate_per_kwh)?.energy_rate_per_kwh != null ? `₹${num(tariffs.find((t) => t.energy_rate_per_kwh).energy_rate_per_kwh)}/kWh` : "—"} />
        <Fact label="Energy bills" value={bills.length ? `${bills.length} month${bills.length > 1 ? "s" : ""}` : "—"} />
        <Fact label="Measurements" value={readings.length ? String(readings.length) : "—"} />
        {unit.operating_hours_per_year != null && <Fact label="Plant runs" value={`${num(unit.operating_hours_per_year, 0)} h/yr`} />}
      </dl>

      {readings.length > 0 && onStart && (
        <ul className="border-t border-rule px-5 py-3 text-sm">
          {readings.map((r, i) => (
            <li key={i} className="flex justify-between gap-4 py-0.5">
              <span>{r.parameter}{r.equipment_name ? ` (${r.equipment_name})` : ""}</span>
              <span className="whitespace-nowrap">{num(r.value, 3)} {r.unit}</span>
            </li>
          ))}
        </ul>
      )}

      {unverified.length > 0 && (
        <div className="border-t border-rule bg-signal/5 px-5 py-3 text-sm">
          <p className="flex items-center gap-1.5 font-semibold"><AlertTriangle className="h-4 w-4 text-signal" /> Please check these</p>
          <p className="mt-0.5">I filled these in but couldn't find them in what you wrote. If any is wrong, type the right figure below.</p>
          <ul className="mt-1 list-disc pl-5">{unverified.map((u) => <li key={u}>{u}</li>)}</ul>
        </div>
      )}

      {(critical.length > 0 || helpful.length > 0) && (
        <div className="space-y-3 border-t border-rule px-5 py-3 text-sm">
          {critical.length > 0 && (
            <div>
              <p className="font-semibold">Needed to cost measures</p>
              <ol className="mt-1 list-decimal space-y-0.5 pl-5">{critical.map((c) => <li key={c}>{c}</li>)}</ol>
            </div>
          )}
          {helpful.length > 0 && (
            <div>
              <p className="font-semibold">Would sharpen the figures</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">{helpful.map((c) => <li key={c}>{c}</li>)}</ul>
            </div>
          )}
        </div>
      )}

      {onStart && (
        <div className="flex flex-wrap items-center gap-3 border-t border-ink px-5 py-3">
          <button onClick={onStart} className="flex items-center gap-2 bg-ink px-4 py-2 text-sm font-semibold text-paper hover:bg-signal">
            {critical.length ? "Start with what I have" : "Looks right, start the audit"} <ArrowRight className="h-4 w-4" />
          </button>
          <p className="text-sm">{critical.length ? "Or add the missing figures below first." : "Or type a correction below."}</p>
        </div>
      )}
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt>{label}</dt>
      <dd className="font-semibold">{value}</dd>
    </div>
  );
}
