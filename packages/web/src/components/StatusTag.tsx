import { Status } from "../api";

const LABEL: Record<Status, string> = {
  new: "Not started",
  reading: "Reading your data",
  confirming: "Check the baseline",
  running: "Working",
  waiting: "Needs your input",
  done: "Complete",
  stopped: "Stopped",
  error: "Failed",
};

export default function StatusTag({ status }: { status: Status }) {
  const live = status === "running" || status === "waiting" || status === "reading";
  return (
    <span className="inline-flex items-center gap-2 text-sm">
      <span
        className={`block h-2 w-2 ${status === "done" ? "bg-ink" : status === "error" || status === "stopped" ? "bg-signal" : live ? "bg-signal pulse-dot" : "border border-muted"}`}
      />
      {LABEL[status]}
    </span>
  );
}
