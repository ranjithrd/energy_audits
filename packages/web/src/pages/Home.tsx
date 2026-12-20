import { ArrowUpRight, Pencil, Plus, Trash2 } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, AuditSummary } from "../api";
import { money } from "../format";
import Header from "../components/Header";
import Menu from "../components/Menu";
import StatusTag from "../components/StatusTag";

export default function Home() {
  const navigate = useNavigate();
  const [audits, setAudits] = useState<AuditSummary[] | null>(null);
  const [name, setName] = useState("");

  const load = () => api.list().then(setAudits);
  useEffect(() => {
    load();
  }, []);

  async function create(e: FormEvent) {
    e.preventDefault();
    const audit = await api.create(name || "Untitled audit");
    navigate(`/audits/${audit.id}`);
  }

  async function rename(a: AuditSummary) {
    const next = prompt("Rename audit", a.name);
    if (next?.trim()) await api.rename(a.id, next.trim()).then(load);
  }

  async function remove(a: AuditSummary) {
    if (confirm(`Delete "${a.name}"? This can't be undone.`)) await api.remove(a.id).then(load);
  }

  return (
    <div className="flex min-h-full flex-col">
      <Header />
      <main className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-5 sm:py-12">
        <div className="grid grid-cols-12 gap-6 border-b border-ink pb-10">
          <div className="col-span-12 md:col-span-7">
            <h1 className="text-4xl sm:text-5xl font-semibold tracking-tight">Your audits</h1>
          </div>
          <form onSubmit={create} className="col-span-12 flex items-end gap-0 md:col-span-5">
            <label className="flex-1">
              <span className="text-sm font-semibold">Start a new audit</span>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Plant name, e.g. Alwar oil mill"
                className="mt-2 w-full border-b-2 border-ink bg-transparent py-2 outline-none placeholder:text-muted/60 focus:border-signal"
              />
            </label>
            <button className="flex h-11 items-center gap-2 bg-ink px-4 text-sm font-semibold text-paper hover:bg-signal">
              <Plus className="h-4 w-4" /> Create
            </button>
          </form>
        </div>

        {audits && audits.length === 0 && (
          <div className="py-24 text-center">
            <p className="text-2xl font-semibold">No audits yet.</p>
            <p className="mt-2">Give your first audit a name above, then the assistant will guide you through it.</p>
          </div>
        )}

        {!!audits?.length && (<div className="hidden grid-cols-12 border-b border-rule py-3 label md:grid">
          <span className="col-span-6">Name</span>
          <span className="col-span-2">Status</span>
          <span className="col-span-1 text-right">Measures</span>
          <span className="col-span-2 text-right">Savings</span>
        </div>)}
        {audits?.map((a) => (
          <Link
            key={a.id}
            to={`/audits/${a.id}`}
            className="group grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 border-b border-rule py-5 hover:bg-white md:grid-cols-12 md:gap-y-0"
          >
            <span className="flex min-w-0 items-center gap-3 md:col-span-6">
              <span className="truncate text-xl font-semibold tracking-tight group-hover:text-signal">{a.name}</span>
              <ArrowUpRight className="hidden h-4 w-4 opacity-0 transition group-hover:opacity-100 md:block" />
              <span className="ml-auto hidden pr-6 text-xs text-muted lg:inline">{new Date(a.updated_at * 1000).toLocaleString()}</span>
            </span>
            <span className="col-start-1 row-start-2 md:col-span-2 md:col-start-auto md:row-start-auto"><StatusTag status={a.status} /></span>
            <span className="hidden text-right text-lg md:col-span-1 md:block">{a.measure_count}</span>
            <span className="col-start-1 row-start-3 text-lg font-semibold md:col-span-2 md:col-start-auto md:row-start-auto md:text-right">{a.measure_count ? `${money(a.annual_savings)}/yr` : ""}</span>
            <span className="col-start-2 row-span-3 row-start-1 flex justify-end md:col-span-1 md:col-start-auto md:row-span-1 md:row-start-auto">
              <Menu
                items={[
                  { label: "Rename", icon: <Pencil className="h-4 w-4" />, onClick: () => rename(a) },
                  { label: "Delete", icon: <Trash2 className="h-4 w-4" />, onClick: () => remove(a), danger: true },
                ]}
              />
            </span>
          </Link>
        ))}
      </main>
    </div>
  );
}
