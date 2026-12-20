import { BookOpen, Calculator, ChevronRight, CircleAlert, CircleHelp, Flag, Globe, ListChecks, Search, StickyNote, Wrench } from "lucide-react";
import { useState } from "react";
import { AuditEvent } from "../api";
import { CalcTrace } from "./MeasureCard";

type Step = Extract<AuditEvent, { type: "step" }>;

const ICONS: Record<string, typeof Search> = {
  search_cases: Search,
  get_case: BookOpen,
  list_calculators: ListChecks,
  get_calculator_schema: Wrench,
  run_calculator: Calculator,
  research_web: Globe,
  propose_measure: Flag,
  propose_indicative: Flag,
  ask_user: CircleHelp,
  add_note: StickyNote,
  finish: Flag,
};

export default function StepLine({ step }: { step: Step }) {
  const [open, setOpen] = useState(false);
  const Icon = step.ok ? (ICONS[step.tool] ?? Wrench) : CircleAlert;
  return (
    <div>
      <button
        onClick={() => setOpen(!open)}
        className={`group flex w-full items-center gap-3 py-1.5 text-left text-sm ${step.ok ? "text-muted hover:text-ink" : "text-signal"}`}
      >
        <Icon className="h-3.5 w-3.5 shrink-0" />
        <span className="flex-1 truncate">{step.summary}</span>
        <ChevronRight className={`h-3.5 w-3.5 shrink-0 opacity-0 transition group-hover:opacity-100 ${open ? "rotate-90 opacity-100" : ""}`} />
      </button>
      {open && (
        <div className="mb-3 ml-6.5 border-l border-ink pl-4 text-sm">
          <StepDetail step={step} />
        </div>
      )}
    </div>
  );
}

function StepDetail({ step }: { step: Step }) {
  const { tool, arguments: args, result } = step;
  if (tool === "run_calculator" && result.outputs) {
    return (
      <CalcTrace
        calc={{ calculator_name: args.name, inputs: args.inputs, outputs: result.outputs, trace: result.trace }}
        sources={args.input_sources}
      />
    );
  }
  if (tool === "search_cases" && result.cases) {
    return (
      <div className="space-y-3 py-1">
        <p className="label">Query · {args.family ?? "any family"}</p>
        {result.cases.map((c: { case_id: string; type: string; card: string }) => (
          <div key={c.case_id}>
            <p className="font-mono text-xs text-ink">{c.case_id} <span className="text-muted">· {c.type}</span></p>
            <p className="mt-1 line-clamp-4 whitespace-pre-line text-muted">{c.card}</p>
          </div>
        ))}
      </div>
    );
  }
  return (
    <div className="space-y-2 py-1">
      <p className="label">Arguments</p>
      <Json value={args} />
      <p className="label">Result</p>
      <Json value={result} />
    </div>
  );
}

function Json({ value }: { value: unknown }) {
  return (
    <pre className="max-h-80 overflow-auto bg-white p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap text-ink">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}
