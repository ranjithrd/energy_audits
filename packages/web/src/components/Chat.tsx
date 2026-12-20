import { ArrowUp, FileText, Paperclip } from "lucide-react";
import { FormEvent, KeyboardEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Asked, AuditEvent, Status } from "../api";
import { money } from "../format";
import { totals } from "../totals";
import BaselineCard from "./BaselineCard";
import { ConfidenceBadge } from "./Confidence";
import Notes from "./Notes";
import QuestionCard from "./QuestionCard";
import StepGroup from "./StepGroup";

type Step = Extract<AuditEvent, { type: "step" }>;
type Item = { kind: "event"; event: AuditEvent } | { kind: "steps"; steps: Step[]; key: number };

interface Props {
  events: AuditEvent[];
  status: Status;
  onSend: (body: { text?: string; sample?: string }) => Promise<void>;
  onUpload: (file: File) => Promise<void>;
  onStart: () => Promise<void>;
}

/** Consecutive agent steps collapse into one group, so the chat reads as a conversation. */
function group(events: AuditEvent[]): Item[] {
  const items: Item[] = [];
  for (const e of events) {
    // An accepted proposal already shows as its "New measure" line.
    if (e.type === "step" && e.ok && e.tool.startsWith("propose_")) continue;
    const last = items.at(-1);
    if (e.type === "step") {
      if (last?.kind === "steps") last.steps.push(e);
      else items.push({ kind: "steps", steps: [e], key: e.seq });
    } else items.push({ kind: "event", event: e });
  }
  return items;
}

export default function Chat({ events, status, onSend, onUpload, onStart }: Props) {
  const [text, setText] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  const file = useRef<HTMLInputElement>(null);

  // Follow new events only while the reader is at the bottom; don't yank them away from what they're reading.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  }, [events.length, status]);
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, []);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    if (!text.trim()) return;
    const t = text;
    setText("");
    pinned.current = true;
    await onSend({ text: t });
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  const items = group(events);
  const lastOptions = events.findLast((e) => e.type === "message" && e.options)?.seq;
  const lastDraft = events.findLast((e) => e.type === "baseline" && e.draft)?.seq;
  const placeholder =
    status === "waiting"
      ? "Type your answer, e.g. the boiler runs 6000 hours a year"
      : status === "new"
        ? "Describe your plant, or attach a file…"
        : status === "confirming"
          ? "Add or correct anything, e.g. the boiler runs 6000 h/yr"
          : "Message the assistant…";

  return (
    <section className="relative flex min-h-0 flex-1 flex-col border-rule lg:border-r">
      <div
        ref={scroller}
        onScroll={(e) => {
          const el = e.currentTarget;
          pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
        className="min-h-0 flex-1 overflow-y-auto px-4 pt-6 pb-40 sm:px-6 md:px-10"
      >
        <div className="mx-auto max-w-2xl space-y-2">
          {items.map((item, i) =>
            item.kind === "steps" ? (
              <StepGroup key={item.key} steps={item.steps} live={i === items.length - 1 && status === "running"} />
            ) : (
              <EventView key={item.event.seq} e={item.event} status={status} lastOptions={lastOptions} lastDraft={lastDraft} events={events} onSend={onSend} onStart={onStart} />
            ),
          )}
          {((status === "running" && items.at(-1)?.kind !== "steps") || status === "reading") && (
            <div className="flex items-center gap-2 py-2 text-sm text-muted">
              <span className="pulse-dot block h-2 w-2 bg-signal" /> {status === "reading" ? "Reading what you gave me…" : "Working…"}
            </div>
          )}
        </div>
      </div>

      <form onSubmit={submit} className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-paper via-paper/95 to-transparent pt-10 pb-4 sm:pb-6 px-4 sm:px-6 md:px-10">
        <div className={`mx-auto flex max-w-2xl items-end gap-2 border-2 bg-white p-2 shadow-[6px_6px_0_0_#111] ${status === "waiting" ? "border-signal" : "border-ink"}`}>
          <input
            ref={file}
            type="file"
            accept=".csv,.xlsx,.xls,.pdf,.json"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onUpload(f);
              e.target.value = "";
            }}
          />
          <button type="button" onClick={() => file.current?.click()} title="Attach a file (CSV, XLSX, PDF or unit JSON)" aria-label="Attach a file" className="flex h-10 w-10 items-center justify-center hover:bg-paper">
            <Paperclip className="h-5 w-5" />
          </button>
          <textarea
            rows={1}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKey}
            placeholder={placeholder}
            className="max-h-40 min-h-10 flex-1 resize-none bg-transparent py-2 text-[16px] outline-none placeholder:text-muted"
          />
          <button disabled={!text.trim()} aria-label="Send" className="flex h-10 w-10 items-center justify-center bg-ink text-paper hover:bg-signal disabled:bg-rule">
            <ArrowUp className="h-5 w-5" />
          </button>
        </div>
      </form>
    </section>
  );
}

interface EventProps {
  e: AuditEvent;
  status: Status;
  lastOptions?: number;
  lastDraft?: number;
  events: AuditEvent[];
  onSend: Props["onSend"];
  onStart: Props["onStart"];
}

function EventView({ e, status, lastOptions, lastDraft, events, onSend, onStart }: EventProps) {
  switch (e.type) {
    case "message":
      if (e.role === "user")
        return (
          <div className="flex justify-end py-2">
            <p className="max-w-[80%] border border-rule bg-[#ebe8e1] px-4 py-3 whitespace-pre-line">{e.text}</p>
          </div>
        );
      return (
        <div className="py-2">
          <p className="text-[16px] leading-relaxed">{e.text}</p>
          {e.options && status === "new" && e.seq === lastOptions && (
            <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {e.options.map((o) => (
                <button key={o.slug} onClick={() => onSend({ sample: o.slug })} className="border border-ink px-3 py-2.5 text-left text-sm font-semibold hover:bg-ink hover:text-paper">
                  {o.label}
                </button>
              ))}
            </div>
          )}
        </div>
      );
    case "upload":
      return (
        <div className="flex justify-end py-1">
          <span className="flex items-center gap-2 border border-ink px-3 py-2 text-sm">
            <FileText className="h-4 w-4" /> {e.filename} · {(e.size / 1024).toFixed(1)} KB
          </span>
        </div>
      );
    case "withdrawn":
      return (
        <div className="border-l-2 border-ink bg-white py-2.5 pr-3 pl-4 text-[15px]">
          <span className="font-semibold">Removed:</span> {e.title}
        </div>
      );
    case "baseline":
      return (
        <BaselineCard
          unit={e.unit}
          critical={e.critical}
          helpful={e.helpful}
          unverified={e.unverified}
          onStart={e.draft && e.seq === lastDraft && status === "confirming" ? onStart : undefined}
        />
      );
    case "measure":
      return (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-l-2 border-signal bg-white py-2.5 pr-3 pl-4">
          <span className="min-w-0 basis-full text-[15px] sm:flex-1 sm:basis-0 sm:truncate">
            <span className="font-semibold">New measure:</span> {e.measure.title}
          </span>
          {e.measure.annual_savings_value != null && <span className="shrink-0 text-sm font-semibold">{money(e.measure.annual_savings_value)}/yr</span>}
          <ConfidenceBadge level={e.measure.confidence} />
        </div>
      );
    case "question": {
      const asked: Asked[] = e.asked ?? e.questions.map((q) => ({ question: q, tier: "critical" }));
      const before = events.filter((x) => x.seq < e.seq);
      const refining = before.some((x) => x.type === "measure" || (x.type === "step" && x.tool === "run_calculator" && x.ok));
      const latest = events.findLast((x) => x.type === "question")?.seq === e.seq;
      return (
        <QuestionCard
          asked={asked}
          refining={refining}
          onAnswer={latest && status === "waiting" ? (text) => onSend({ text }) : undefined}
        />
      );
    }
    case "report": {
      const latest = events.findLast((x) => x.type === "report")?.seq === e.seq;
      if (!latest)
        return (
          <p className="border-t border-rule pt-2 text-sm text-muted">
            First result: {e.report.measures.length} measure{e.report.measures.length === 1 ? "" : "s"}. Revised below.
          </p>
        );
      return <Summary report={e.report} events={events} />;
    }
  }
}

function Summary({ report, events }: { report: { notes: string[]; measures: any[] }; events: AuditEvent[] }) {
  const t = totals(report.measures);
  const questions = events.filter((e) => e.type === "question").length;
  return (
    <div className="mt-4 border-t-2 border-ink pt-4">
      <p className="text-lg font-semibold">Audit complete</p>
      <p className="mt-1 text-[16px] leading-relaxed">
        {report.measures.length === 0
          ? "I couldn't find a measure I could back with data. The notes below say why."
          : `${report.measures.length} measure${report.measures.length > 1 ? "s" : ""} found` +
            (t.counted.length ? `, saving about ${money(t.savings)} a year` : "") +
            (t.needData.length ? `; ${t.needData.length} need more data before they can be costed` : "") +
            `. Each one is detailed under Measures.`}
        {questions > 0 && " Answers you gave are used in the figures."}
        {" "}To change it, reject a measure or give new figures below.
      </p>
      <Notes notes={report.notes} />
    </div>
  );
}
