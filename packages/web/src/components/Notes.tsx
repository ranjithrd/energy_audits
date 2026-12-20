import { ChevronRight } from "lucide-react";
import { useState } from "react";

// The agent's notes, grouped by what they are for the owner, with case ids turned into a count.
const GROUPS: { title: string; match: (n: string) => boolean; strip?: RegExp }[] = [
  { title: "Changes you asked for", match: (n) => n.startsWith("Withdrew "), strip: /^Withdrew /},
  { title: "Corrected after review", match: (n) => n.startsWith("Reviewer flagged"), strip: /^Reviewer flagged \(the agent then revised\):\s*/ },
  { title: "Worth knowing", match: () => true },
];
const CASES = /\s*\[([^\]]+)\]\s*$/;

function clean(note: string, strip?: RegExp): { text: string; cases: number } {
  const match = note.match(CASES);
  const text = (match ? note.slice(0, match.index) : note).replace(strip ?? /^$/, "");
  return { text: text.charAt(0).toUpperCase() + text.slice(1), cases: match ? match[1].split(",").length : 0 };
}

export default function Notes({ notes }: { notes: string[] }) {
  const [open, setOpen] = useState(false);
  if (!notes.length) return null;
  const used = new Set<string>();
  const groups = GROUPS.map((g) => {
    const items = notes.filter((n) => !used.has(n) && g.match(n));
    items.forEach((n) => used.add(n));
    return { ...g, items };
  }).filter((g) => g.items.length);
  return (
    <div className="mt-4">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex items-center gap-1.5 text-sm font-semibold">
        <ChevronRight className={`h-4 w-4 transition ${open ? "rotate-90" : ""}`} />
        Notes ({notes.length})
      </button>
      {open && (
        <div className="mt-3 space-y-4 border-l-2 border-rule pl-4">
          {groups.map((g) => (
            <section key={g.title}>
              <h4 className="text-sm font-semibold">{g.title}</h4>
              <ul className="mt-1.5 space-y-2.5">
                {g.items.map((n, i) => {
                  const { text, cases } = clean(n, g.strip);
                  return (
                    <li key={i} className="text-[14px] leading-relaxed">
                      {text}
                      {cases > 0 && <span className="mt-0.5 block text-xs text-muted">Based on {cases} similar project{cases > 1 ? "s" : ""}</span>}
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
