import { ChevronRight } from "lucide-react";
import { useState } from "react";
import { AuditEvent } from "../api";
import StepLine from "./StepLine";

type Step = Extract<AuditEvent, { type: "step" }>;

const VERBS: [string[], (n: number) => string][] = [
  [["search_cases"], (n) => `searched similar projects${n > 1 ? ` ${n}×` : ""}`],
  [["get_case"], (n) => `read ${n} project${n > 1 ? "s" : ""}`],
  [["run_calculator"], (n) => `ran ${n} calculation${n > 1 ? "s" : ""}`],
  [["research_web"], (n) => `searched the web${n > 1 ? ` ${n}×` : ""}`],
  [["propose_measure", "propose_indicative"], (n) => `proposed ${n} measure${n > 1 ? "s" : ""}`],
  [["add_note"], (n) => `noted ${n} point${n > 1 ? "s" : ""}`],
  [["ask_user"], () => "read your answers"],
  [["list_calculators", "get_calculator_schema"], (n) => `checked ${n} calculator${n > 1 ? "s" : ""}`],
  [["withdraw_measure"], (n) => `removed ${n} measure${n > 1 ? "s" : ""}`],
];

function describe(steps: Step[]): string {
  const parts = VERBS.map(([tools, say]) => [steps.filter((s) => tools.includes(s.tool) && s.ok).length, say] as const)
    .filter(([n]) => n > 0)
    .map(([n, say]) => say(n));
  const text = parts.length ? parts.join(", ") : "looked things up";
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** A run of agent steps: one summary line, the individual steps on click. While live, the latest step shows. */
export default function StepGroup({ steps, live }: { steps: Step[]; live: boolean }) {
  const [open, setOpen] = useState(false);
  const failed = steps.filter((s) => !s.ok).length;
  return (
    <div>
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-2 py-1.5 text-left text-sm text-muted hover:text-ink">
        <ChevronRight className={`h-3.5 w-3.5 shrink-0 transition ${open ? "rotate-90" : ""}`} />
        {live && <span className="pulse-dot block h-2 w-2 shrink-0 bg-signal" />}
        <span className="truncate">
          {live && !open ? steps.at(-1)!.summary : describe(steps)}
          {failed > 0 && !live && ` · ${failed} retried`}
        </span>
      </button>
      {open && (
        <div className="mb-2 ml-1.5 border-l border-rule pl-4">
          {steps.map((s) => <StepLine key={s.seq} step={s} />)}
        </div>
      )}
    </div>
  );
}
