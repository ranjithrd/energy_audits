// Thin client for the agent's FastAPI service (proxied under /api by Vite).
export type Confidence = "calculated" | "estimated" | "indicative";

export interface CalcResult {
  calculator_name: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, number>;
  trace: string[];
}

export interface CaseChunk {
  source_id: string;
  source_type: string;
  text: string;
  source_document?: string | null;
}

export interface Measure {
  title: string;
  technology: string;
  description: string;
  annual_savings_value: number | null;
  investment: number | null;
  payback_years: number | null;
  co2_savings_tonnes_per_year: number | null;
  cited_cases: CaseChunk[];
  calculation: CalcResult | null;
  finance: CalcResult | null;
  input_sources: Record<string, string>;
  missing_inputs: string[];
  confidence: Confidence | null;
  equipment?: string | null;
  precedent_range?: PrecedentRange | null;
}

export interface PrecedentRange {
  cases: number;
  annual_savings_min: number | null;
  annual_savings_max: number | null;
  payback_years_min: number | null;
  payback_years_max: number | null;
}

export interface Asked { question: string; tier: "critical" | "helpful"; unlocks?: string; unit?: string; hint?: string; example?: string }

export interface Option { slug: string; label: string }

export type AuditEvent = { seq: number; ts: number } & (
  | { type: "message"; role: "agent" | "user"; text: string; options?: Option[] }
  | { type: "upload"; role: "user"; filename: string; size: number }
  | { type: "baseline"; unit: Record<string, any>; draft?: boolean; critical?: string[]; helpful?: string[]; unverified?: string[] }
  | { type: "step"; tool: string; summary: string; ok: boolean; arguments: any; result: any }
  | { type: "measure"; measure: Measure }
  | { type: "question"; questions: string[]; asked?: Asked[] }
  | { type: "withdrawn"; title: string }
  | { type: "report"; report: { notes: string[]; measures: Measure[] } }
);

export type Status = "new" | "reading" | "confirming" | "running" | "waiting" | "done" | "stopped" | "error";

export interface AuditSummary {
  id: string;
  name: string;
  status: Status;
  created_at: number;
  updated_at: number;
  measure_count: number;
  annual_savings: number;
}

export interface AuditSession extends Omit<AuditSummary, "measure_count" | "annual_savings"> {
  events: AuditEvent[];
}

const TOKEN_KEY = "audit-token";
export const isLoggedIn = () => !!localStorage.getItem(TOKEN_KEY);
const authHeader = () => ({ Authorization: `Bearer ${localStorage.getItem(TOKEN_KEY) ?? ""}` });

export function logout() {
  fetch("/api/logout", { method: "POST", headers: authHeader() }).catch(() => {});
  localStorage.removeItem(TOKEN_KEY);
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = authHeader();
  if (init.body && !(init.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const res = await fetch(`/api${path}`, { ...init, headers: { ...headers, ...(init.headers ?? {}) } });
  if (res.status === 401 && path !== "/login") {
    localStorage.removeItem(TOKEN_KEY);
    window.location.href = "/login";
  }
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText);
  return res.json();
}

export const api = {
  async login(username: string, password: string) {
    const r = await call<{ token: string }>("/login", { method: "POST", body: JSON.stringify({ username, password }) });
    localStorage.setItem(TOKEN_KEY, r.token);
  },
  calculatorUnits: () => call<Record<string, Record<string, string>>>("/calculators"),
  list: () => call<AuditSummary[]>("/audits"),
  create: (name: string) => call<AuditSession>("/audits", { method: "POST", body: JSON.stringify({ name }) }),
  get: (id: string) => call<AuditSession>(`/audits/${id}`),
  rename: (id: string, name: string) => call(`/audits/${id}`, { method: "PATCH", body: JSON.stringify({ name }) }),
  remove: (id: string) => call(`/audits/${id}`, { method: "DELETE" }),
  send: (id: string, body: { text?: string; sample?: string }) =>
    call<{ status: Status }>(`/audits/${id}/messages`, { method: "POST", body: JSON.stringify(body) }),
  start: (id: string) => call<{ status: Status }>(`/audits/${id}/start`, { method: "POST" }),
  stop: (id: string) => call(`/audits/${id}/stop`, { method: "POST" }),
  /** Downloads the audit's PDF report (the auth header rules out a plain link). */
  async downloadPdf(id: string, name: string) {
    const res = await fetch(`/api/audits/${id}/report.pdf`, { headers: authHeader() });
    if (!res.ok) throw new Error("Couldn't build the report");
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: `${name} - energy audit.pdf` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  },
  async viewReport(id: string) {
    const tab = window.open("", "_blank");
    const res = await fetch(`/api/audits/${id}/report.html`, { headers: authHeader() });
    const url = URL.createObjectURL(new Blob([await res.text()], { type: "text/html" }));
    if (tab) tab.location.href = url;
  },
  upload(id: string, file: File) {
    const form = new FormData();
    form.append("file", file);
    return call<{ status: Status }>(`/audits/${id}/uploads`, { method: "POST", body: form });
  },
};

/** Reads the server-sent event stream with fetch, since EventSource can't send the auth header. */
export async function stream(
  id: string,
  after: number,
  onEvent: (e: AuditEvent) => void,
  onStatus: (s: Status) => void,
  signal: AbortSignal,
) {
  const res = await fetch(`/api/audits/${id}/stream?after=${after}`, {
    headers: authHeader(),
    signal,
  });
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const isStatus = block.startsWith("event: status");
      const data = block.split("\n").find((l) => l.startsWith("data: "));
      if (!data) continue;
      const payload = JSON.parse(data.slice(6));
      if (isStatus) onStatus(payload.status);
      else onEvent(payload);
    }
  }
}

