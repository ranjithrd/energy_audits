import { Download, FileText, Pencil, Square, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, AuditEvent, AuditSession, Measure, Status, stream } from "../api";
import Chat from "../components/Chat";
import Header from "../components/Header";
import MeasuresPanel from "../components/MeasuresPanel";
import Menu from "../components/Menu";
import StatusTag from "../components/StatusTag";

export default function AuditPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [session, setSession] = useState<AuditSession | null>(null);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [status, setStatus] = useState<Status>("new");
  const [tab, setTab] = useState<"chat" | "measures">("chat");
  const [busy, setBusy] = useState(false);
  const streaming = useRef<AbortController | null>(null);
  const lastSeq = useRef(-1);

  const follow = useCallback(() => {
    streaming.current?.abort();
    const ctrl = new AbortController();
    streaming.current = ctrl;
    stream(
      id,
      lastSeq.current,
      (e) => {
        if (e.seq <= lastSeq.current) return;
        lastSeq.current = e.seq;
        setEvents((prev) => [...prev, e]);
      },
      setStatus,
      ctrl.signal,
    ).catch(() => {});
  }, [id]);

  useEffect(() => {
    api.get(id).then((s) => {
      setSession(s);
      setEvents(s.events);
      setStatus(s.status);
      lastSeq.current = s.events.at(-1)?.seq ?? -1;
      follow();
    }).catch(() => navigate("/"));
    return () => streaming.current?.abort();
  }, [id, follow, navigate]);

  // Measures keyed by title while the audit runs (proposing again under a title replaces the measure);
  // once the report arrives it is the final word, since a review can re-propose under a new title.
  const measures = useMemo(() => {
    // The latest report is the final word; events after it (a revision under way) apply on top.
    const reportAt = events.findLastIndex((e) => e.type === "report");
    const report = events[reportAt];
    const byTitle = new Map<string, Measure>(
      report?.type === "report" ? report.report.measures.map((m) => [m.title, m] as const) : [],
    );
    for (const e of events.slice(reportAt + 1)) {
      if (e.type === "measure") byTitle.set(e.measure.title, e.measure);
      if (e.type === "withdrawn") byTitle.delete(e.title);
    }
    return [...byTitle.values()];
  }, [events]);

  async function send(body: { text?: string; sample?: string }) {
    await api.send(id, body);
    follow();
  }

  async function startAudit() {
    await api.start(id);
    follow();
  }

  async function upload(file: File) {
    await api.upload(id, file);
    follow();
  }

  async function rename() {
    const next = prompt("Rename audit", session?.name);
    if (next?.trim()) {
      await api.rename(id, next.trim());
      setSession((s) => s && { ...s, name: next.trim() });
    }
  }

  async function remove() {
    if (confirm(`Delete "${session?.name}"? This can't be undone.`)) {
      await api.remove(id);
      navigate("/");
    }
  }

  async function download() {
    setBusy(true);
    try {
      await api.downloadPdf(id, session?.name ?? "audit");
    } finally {
      setBusy(false);
    }
  }

  const active = status === "running" || status === "waiting";

  return (
    <div className="flex h-full flex-col">
      <Header>
        <span className="text-rule">/</span>
        <h1 className="truncate text-sm font-semibold">{session?.name}</h1>
        <span className="hidden sm:inline-flex"><StatusTag status={status} /></span>
        <div className="ml-auto flex items-center gap-2">
          {active && (
            <button onClick={() => api.stop(id)} className="flex h-8 items-center gap-1.5 border border-ink px-2.5 text-sm hover:bg-ink hover:text-paper">
              <Square className="h-3 w-3 fill-current" /> Stop
            </button>
          )}
          {measures.length > 0 && (
            <button onClick={download} disabled={busy} className="flex h-8 items-center gap-1.5 bg-ink px-3 text-sm font-semibold text-paper hover:bg-signal disabled:opacity-60">
              <Download className="h-4 w-4" /> <span className="hidden sm:inline">{busy ? "Preparing…" : "Download PDF"}</span>
            </button>
          )}
          <Menu
            items={[
              ...(measures.length ? [{ label: "View report", icon: <FileText className="h-4 w-4" />, onClick: () => api.viewReport(id) }] : []),
              { label: "Rename", icon: <Pencil className="h-4 w-4" />, onClick: rename },
              { label: "Delete audit", icon: <Trash2 className="h-4 w-4" />, onClick: remove, danger: true },
            ]}
          />
        </div>
      </Header>
      {/* Below lg the two columns become tabs; the measures tab shows a count so new ones are noticed. */}
      <div className="flex shrink-0 border-b border-ink lg:hidden">
        {(["chat", "measures"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)} className={`flex-1 py-2.5 text-sm font-semibold ${tab === t ? "bg-ink text-paper" : ""}`}>
            {t === "chat" ? "Chat" : `Measures${measures.length ? ` (${measures.length})` : ""}`}
          </button>
        ))}
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-12">
        <div className={`min-h-0 lg:col-span-7 ${tab === "chat" ? "flex" : "hidden"} flex-col lg:flex`}>
          <Chat events={events} status={status} onSend={send} onUpload={upload} onStart={startAudit} />
        </div>
        <div className={`min-h-0 lg:col-span-5 ${tab === "measures" ? "flex" : "hidden"} flex-col lg:flex`}>
          <MeasuresPanel measures={measures} status={status} />
        </div>
      </div>
    </div>
  );
}
