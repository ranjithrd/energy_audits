import { Confidence } from "../api";

export const CONFIDENCE: Record<Confidence, { label: string; meaning: string; cls: string }> = {
  calculated: { label: "Calculated", meaning: "Worked out from your plant's own data", cls: "bg-ink text-paper border-ink" },
  estimated: { label: "Estimated", meaning: "Uses some figures from similar plants — confirm on site", cls: "text-est border-est" },
  indicative: { label: "Needs data", meaning: "Worth doing, but needs more data before it can be costed", cls: "text-ink border-ink border-dashed" },
};

export function ConfidenceBadge({ level }: { level: Confidence | null }) {
  if (!level) return null;
  const c = CONFIDENCE[level];
  return (
    <span title={c.meaning} className={`inline-block shrink-0 border px-1.5 py-0.5 text-[10px] font-semibold tracking-[0.1em] whitespace-nowrap uppercase ${c.cls}`}>
      {c.label}
    </span>
  );
}
