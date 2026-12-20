import { CircleHelp } from "lucide-react";
import { FormEvent, useState } from "react";
import { Asked } from "../api";

interface Props {
  asked: Asked[];
  /** True once the agent has a first result, so the questions refine it rather than unlock it. */
  refining: boolean;
  /** Set while this question is the one the agent is waiting on. */
  onAnswer?: (text: string) => void;
}

// The agent's "unlocks" sometimes carries an internal name in brackets ("(pump_fan_affinity)").
const plain = (s: string) => s.replace(/\s*\([a-z0-9_]+\)/g, "").trim();
const DONT_KNOW = "don't know, use a typical value";

/** The agent's one round of questions as a short form: one field per figure, with its unit, a hint on
 * where to find it, a typical value, and a way to skip any or all of them. */
export default function QuestionCard({ asked, refining, onAnswer }: Props) {
  const [values, setValues] = useState<string[]>(asked.map(() => ""));
  const [skipped, setSkipped] = useState<boolean[]>(asked.map(() => false));
  const groups = [
    { title: refining ? "Would make the result firmer" : "Needed to work out the savings", tier: "critical" },
    { title: "Optional, if you have it", tier: "helpful" },
  ]
    .map((g) => ({ ...g, items: asked.map((q, i) => ({ q, i })).filter(({ q }) => q.tier === g.tier) }))
    .filter((g) => g.items.length);

  function send(skipAll: boolean) {
    const lines = asked.map((q, i) =>
      skipAll || skipped[i] || !values[i].trim()
        ? `${plain(q.question)}: ${DONT_KNOW}`
        : `${plain(q.question)}: ${values[i].trim()} ${q.unit ?? ""}`.trim(),
    );
    onAnswer?.(lines.join("\n"));
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    send(false);
  }

  const toggle = (i: number) => setSkipped(skipped.map((s, j) => (j === i ? !s : s)));
  return (
    <form onSubmit={submit} className="my-3 border-2 border-ink bg-white">
      <div className="border-b border-rule px-5 pt-4 pb-3">
        <p className="flex items-center gap-2 font-semibold">
          <CircleHelp className="h-4 w-4 text-signal" />
          {asked.length === 1 ? "One question before I calculate" : `${asked.length} questions before I calculate`}
        </p>
        <p className="mt-1 text-sm">
          I'll only ask once. Answer what you know; for anything you skip I'll use a typical value from similar
          plants and mark the result as estimated.
        </p>
      </div>
      {groups.map((g) => (
        <fieldset key={g.tier} className="px-5 py-3">
          {groups.length > 1 && <legend className="pt-1 text-sm font-semibold">{g.title}</legend>}
          <div className="space-y-4">
            {g.items.map(({ q, i }) => (
              <div key={i}>
                <label htmlFor={`q${i}`} className="block text-[15px]">{plain(q.question)}</label>
                {q.hint && <p className="text-[13px]">{q.hint}</p>}
                {(q.example || q.unlocks) && (
                  <p className="text-xs text-muted">
                    {q.example && <>Typical: {q.example}</>}
                    {q.example && q.unlocks && " · "}
                    {q.unlocks && <>For {plain(q.unlocks).replace(/^for\s+/i, "").toLowerCase()}</>}
                  </p>
                )}
                {onAnswer && (
                  <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5">
                    <span className={`flex min-w-40 flex-1 items-center border-b-2 ${skipped[i] ? "border-rule" : "border-ink focus-within:border-signal"}`}>
                      <input
                        id={`q${i}`}
                        value={values[i]}
                        disabled={skipped[i]}
                        onChange={(e) => setValues(values.map((v, j) => (j === i ? e.target.value : v)))}
                        className="w-full bg-transparent py-1.5 outline-none disabled:text-muted"
                        placeholder={skipped[i] ? "Typical value will be used" : q.example ? `e.g. ${q.example}` : "Your answer"}
                      />
                      {q.unit && <span className="pl-2 text-sm whitespace-nowrap">{q.unit}</span>}
                    </span>
                    <button
                      type="button"
                      onClick={() => toggle(i)}
                      aria-pressed={skipped[i]}
                      className={`border px-2.5 py-1 text-xs whitespace-nowrap ${skipped[i] ? "border-ink bg-ink text-paper" : "border-ink hover:bg-paper"}`}
                    >
                      {skipped[i] ? "Using a typical value · undo" : "Don't know, use a typical value"}
                    </button>
                  </span>
                )}
              </div>
            ))}
          </div>
        </fieldset>
      ))}
      {onAnswer && (
        <div className="flex flex-wrap items-center gap-3 border-t border-rule px-5 py-3">
          <button className="bg-ink px-4 py-2 text-sm font-semibold text-paper hover:bg-signal">Send answers</button>
          <button type="button" onClick={() => send(true)} className="border border-ink px-4 py-2 text-sm font-semibold hover:bg-paper">
            Skip all, use typical values
          </button>
        </div>
      )}
    </form>
  );
}
