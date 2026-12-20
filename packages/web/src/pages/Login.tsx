import { ArrowRight } from "lucide-react";
import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";

export default function Login() {
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api.login(username, password);
      navigate("/");
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <div className="grid min-h-full grid-cols-1 md:grid-cols-12">
      <section className="relative flex flex-col justify-between gap-10 bg-ink p-6 text-paper sm:p-10 md:col-span-7">
        <div className="flex items-center gap-3">
          <span className="block h-4 w-4 bg-signal" />
          <span className="text-sm font-semibold tracking-wide">Audit Assistant</span>
        </div>
        <div>
          <h1 className="max-w-xl text-4xl sm:text-5xl leading-[1.02] font-semibold tracking-tight md:text-7xl">
            Energy audits,
            <br />
            worked out.
          </h1>
          <p className="mt-8 max-w-md text-lg font-light text-paper/85">
            Every saving comes from a calculator with its inputs sourced — your data, a precedent, or a
            datasheet. Nothing is guessed.
          </p>
        </div>
        <div className="hidden grid-cols-3 gap-6 border-t border-paper/20 pt-6 text-sm text-paper/80 md:grid">
          <span>277 BEE detailed project reports</span>
          <span>380 cluster-manual measures</span>
          <span>Typed calculators</span>
        </div>
      </section>
      <section className="flex items-center justify-center p-6 sm:p-10 md:col-span-5">
        <form onSubmit={submit} className="w-full max-w-sm">
          <p className="label">Sign in</p>
          <h2 className="mt-2 text-3xl font-semibold tracking-tight">Welcome back</h2>
          <label className="mt-10 block">
            <span className="label">Username</span>
            <input
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="mt-2 w-full border-b-2 border-ink bg-transparent py-2 text-lg outline-none focus:border-signal"
            />
          </label>
          <label className="mt-6 block">
            <span className="label">Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-2 w-full border-b-2 border-ink bg-transparent py-2 text-lg outline-none focus:border-signal"
            />
          </label>
          {error && <p className="mt-4 text-sm text-signal">{error}</p>}
          <button className="group mt-10 flex w-full items-center justify-between bg-ink px-5 py-4 text-paper hover:bg-signal">
            <span className="font-semibold">Continue</span>
            <ArrowRight className="h-5 w-5 transition group-hover:translate-x-1" />
          </button>
        </form>
      </section>
    </div>
  );
}
