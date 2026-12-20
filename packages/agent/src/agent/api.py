"""The only FastAPI service in this repo: wraps agent.core.audit so the App (and the
evaluation harness, if useful) can call it over HTTP, and serves the web app's audit sessions.

Run with: uv run python cli.py agent (API only) or cli.py web (web app and API).
AUDIT_ENGINE=live runs the real agent for chat audits; the default, replay, streams stored sample
reports so the web app can be developed without API spend.
"""

import asyncio
import json
import os
from pathlib import Path

import calculators
from contracts import AuditReport, UnitBaseline
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, ValidationError
from shared import ApiLLMClient

from agent.core import AGENT_MODEL, AuditRun, audit
from agent.intake import read_file
from agent.replay import load_samples, seed_demo_audits
from agent.report_pdf import render_html, render_pdf
from agent.runner import Control, GuardedLLM, Runner
from agent.sessions import AuditSession, SessionStore
from agent.web import OpenRouterSearch, WebResearcher

# The service is started from the repo root, where .env holds OPENROUTER_API_KEY.
load_dotenv()
app = FastAPI(title="Energy Audit Agent")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

ROOT = Path(__file__).resolve().parents[4]
# v1 keeps the one account the team demos with; it is seeded on first start, hashed like any other.
DEFAULT_USER = ("admin", "admin")
OPENING = (
    "What would you like to audit? Tell me about the plant: what it makes, its main equipment and how "
    "long it runs, and what you pay for energy. You can also attach bills, equipment lists or an old "
    "audit (CSV, XLSX or PDF), or try a sample plant below."
)
UPLOAD_TEXT_CHARS = 30_000


def _live_audit(unit, on_event, answerer, control: Control) -> AuditRun:
    llm = GuardedLLM(ApiLLMClient(model=AGENT_MODEL, api_key=os.environ["OPENROUTER_API_KEY"]), control)
    return AuditRun(
        unit,
        llm=llm,
        researcher=WebResearcher(llm, OpenRouterSearch(llm)),
        reviewer=None,  # the review round withdrew sound measures and ran past the cap in live web audits
        on_event=on_event,
        answerer=answerer,
        interactive=True,
        max_ask_rounds=1,
    )


def _open_store(path: Path) -> SessionStore:
    store = SessionStore(path)
    if not store.has_users():
        store.add_user(*DEFAULT_USER)
    seed_demo_audits(store, DEFAULT_USER[0])
    for audit_id in store.interrupted():
        text = "The server restarted during this audit, so it stopped. Measures found before then are kept."
        store.append(audit_id, {"type": "message", "role": "agent", "text": text})
        store.set_status(audit_id, "stopped")
    return store


def _reader() -> ApiLLMClient:
    return ApiLLMClient(model=AGENT_MODEL, api_key=os.environ["OPENROUTER_API_KEY"])


LIVE = os.environ.get("AUDIT_ENGINE") == "live"
store = _open_store(Path(os.environ.get("AUDIT_STORE", ROOT / ".audits" / "audits.db")))
runner = Runner(store, _live_audit if LIVE else None, reader=_reader if LIVE else None)
samples = load_samples()


def current_user(authorization: str = Header("")) -> str:
    user = store.user_for(authorization.removeprefix("Bearer ").strip())
    if user is None:
        raise HTTPException(401, "log in first")
    return user


class AuditRequest(BaseModel):
    unit: UnitBaseline
    exclude_cluster: str | None = None


class Login(BaseModel):
    username: str
    password: str


class NewAudit(BaseModel):
    name: str = "Untitled audit"


class Rename(BaseModel):
    name: str


class ChatMessage(BaseModel):
    text: str = ""
    sample: str | None = None


@app.post("/audit", response_model=AuditReport)
def audit_endpoint(request: AuditRequest) -> AuditReport:
    return audit(request.unit, exclude_cluster=request.exclude_cluster)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/login")
def login(body: Login) -> dict[str, str]:
    token = store.login(body.username, body.password)
    if token is None:
        raise HTTPException(401, "wrong username or password")
    return {"token": token, "username": body.username, "engine": "live" if runner.live else "replay"}


@app.post("/logout")
def logout(authorization: str = Header("")) -> dict[str, bool]:
    store.logout(authorization.removeprefix("Bearer ").strip())
    return {"ok": True}


@app.get("/samples", dependencies=[Depends(current_user)])
def list_samples() -> list[dict[str, str]]:
    return [{"slug": s.slug, "label": s.label} for s in samples.values()]


@app.get("/calculators", dependencies=[Depends(current_user)])
def calculator_units() -> dict[str, dict[str, str]]:
    """Each calculator's input units, so the app can label every number in a trace."""
    return {s.name: {f.name: f.unit for f in s.input_fields if f.unit} for s in calculators.list_specs()}


@app.get("/audits")
def list_audits(user: str = Depends(current_user)) -> list[dict]:
    return [s.summary() for s in store.list_for(user)]


@app.post("/audits")
def create_audit(body: NewAudit, user: str = Depends(current_user)) -> dict:
    session = store.create(body.name.strip() or "Untitled audit", user)
    store.append(session.id, {"type": "message", "role": "agent", "text": OPENING, "options": list_samples()})
    return _session(session.id, user).model_dump()


@app.get("/audits/{audit_id}")
def get_audit(audit_id: str, user: str = Depends(current_user)) -> dict:
    return _session(audit_id, user).model_dump()


@app.patch("/audits/{audit_id}")
def rename_audit(audit_id: str, body: Rename, user: str = Depends(current_user)) -> dict:
    _session(audit_id, user)
    store.rename(audit_id, body.name.strip())
    return _session(audit_id, user).summary()


@app.delete("/audits/{audit_id}")
def delete_audit(audit_id: str, user: str = Depends(current_user)) -> dict[str, bool]:
    _session(audit_id, user)
    runner.stop(audit_id)
    return {"deleted": store.delete(audit_id)}


@app.post("/audits/{audit_id}/stop")
def stop_audit(audit_id: str, user: str = Depends(current_user)) -> dict[str, bool]:
    _session(audit_id, user)
    return {"stopping": runner.stop(audit_id)}


@app.post("/audits/{audit_id}/messages")
def post_message(audit_id: str, body: ChatMessage, user: str = Depends(current_user)) -> dict[str, str]:
    session = _session(audit_id, user)
    sample = samples.get(body.sample) if body.sample else None
    text = body.text.strip() or (f"Audit the sample plant: {sample.label}" if sample else "")
    store.append(audit_id, {"type": "message", "role": "user", "text": text})
    if runner.waiting(audit_id):
        runner.answer(audit_id, text)
    elif runner.running(audit_id) or session.status == "reading":
        _reply(audit_id, "I'm still working; I'll pick this up once I'm done.")
    elif session.status == "done" and runner.can_revise(audit_id):
        runner.revise(audit_id, text)
    elif session.status == "done":
        _reply(
            audit_id,
            "I can't revise this audit: it was a replayed sample, or the server restarted since it finished. "
            "Start a new audit to change it.",
        )
    elif sample:
        runner.start(audit_id, sample.unit, sample)
    elif unit := _parse_unit(text):
        _start_uploaded(audit_id, unit)
    else:
        _read_inputs(_session(audit_id, user))
    return {"status": _session(audit_id, user).status}


@app.post("/audits/{audit_id}/start")
def start_audit(audit_id: str, user: str = Depends(current_user)) -> dict[str, str]:
    """Starts the audit on the baseline the user confirmed (the latest draft)."""
    session = _session(audit_id, user)
    draft = _latest_draft(session)
    if session.status != "confirming" or draft is None:
        raise HTTPException(409, "there is no baseline waiting to be confirmed")
    store.append(audit_id, {"type": "message", "role": "user", "text": "Looks right. Start the audit."})
    runner.start(audit_id, draft, announce=False)
    return {"status": _session(audit_id, user).status}


@app.post("/audits/{audit_id}/uploads")
async def upload(audit_id: str, file: UploadFile, user: str = Depends(current_user)) -> dict[str, str]:
    session = _session(audit_id, user)
    content = await file.read()
    try:
        text = read_file(file.filename, content)
    except ValueError as exc:
        text, error = None, str(exc)
    event = {"type": "upload", "role": "user", "filename": file.filename, "size": len(content)}
    store.append(audit_id, {**event, "text": text[:UPLOAD_TEXT_CHARS] if text else None})
    if text is None:
        _reply(audit_id, f"I couldn't read {file.filename}: {error}.")
    elif session.status not in ("new", "confirming", "stopped", "error"):
        _reply(audit_id, f"I've kept {file.filename}. I can use it in a new audit; this one is under way.")
    elif file.filename.endswith(".json") and (unit := _parse_unit(text)):
        _start_uploaded(audit_id, unit)
    else:
        _read_inputs(_session(audit_id, user))
    return {"status": _session(audit_id, user).status}


@app.get("/audits/{audit_id}/report.html", response_class=HTMLResponse)
def report_html(audit_id: str, user: str = Depends(current_user)) -> str:
    return _report_html(_session(audit_id, user))


@app.get("/audits/{audit_id}/report.pdf")
def report_pdf(audit_id: str, user: str = Depends(current_user)) -> Response:
    session = _session(audit_id, user)
    filename = "".join(c if c.isalnum() else "-" for c in session.name).strip("-") or "audit"
    return Response(
        render_pdf(_report_html(session)),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}-energy-audit.pdf"'},
    )


@app.get("/audits/{audit_id}/stream")
async def stream(audit_id: str, after: int = -1, user: str = Depends(current_user)) -> StreamingResponse:
    """Server-sent events from seq after+1 on. Ends once the audit is idle and every event is sent;
    the app reopens it after posting a message."""
    _session(audit_id, user)

    async def events():
        sent = after
        while True:
            session = store.get(audit_id, after=sent)
            if session is None:
                return
            for event in session.events:
                yield f"data: {json.dumps(event, default=str)}\n\n"
                sent = event["seq"]
            yield f"event: status\ndata: {json.dumps({'status': session.status})}\n\n"
            if session.status not in ("running", "waiting", "reading") and not runner.running(audit_id):
                return
            await asyncio.sleep(0.25)

    return StreamingResponse(events(), media_type="text/event-stream")


def _report_html(session: AuditSession) -> str:
    report = next((e["report"] for e in reversed(session.events) if e["type"] == "report"), None)
    if report is None:
        # A stopped audit still gets a report of the measures it found before it stopped.
        measures = {e["measure"]["title"]: e["measure"] for e in session.events if e["type"] == "measure"}
        report = {"unit_name": session.name, "measures": list(measures.values())}
    unit = next((e["unit"] for e in session.events if e["type"] == "baseline"), None)
    answers = [
        e["text"]
        for i, e in enumerate(session.events)
        if e["type"] == "message" and e["role"] == "user" and _answers_question(session.events, i)
    ]
    return render_html(
        session.name,
        UnitBaseline.model_validate(unit) if unit else None,
        AuditReport.model_validate(report),
        answers,
    )


def _answers_question(events: list[dict], index: int) -> bool:
    earlier = [e for e in events[:index] if e["type"] in ("question", "message")]
    return bool(earlier) and earlier[-1]["type"] == "question"


def _read_inputs(session: AuditSession) -> None:
    """Reads everything the user has typed or attached so far into a draft baseline to confirm."""
    if runner.reader is None:
        _reply(
            session.id,
            "This server replays sample plants only, so it can't read your data. Restart it with --live, "
            "or pick a sample plant.",
            options=list_samples(),
        )
        return
    sources = [
        e["text"] if e["type"] == "message" else f"File {e['filename']}:\n{e['text']}"
        for e in session.events
        if e.get("role") == "user" and e.get("text")
    ]
    runner.read_baseline(session.id, session.name, sources, _latest_draft(session))


def _latest_draft(session: AuditSession) -> UnitBaseline | None:
    draft = next((e for e in reversed(session.events) if e["type"] == "baseline" and e.get("draft")), None)
    return UnitBaseline.model_validate(draft["unit"]) if draft else None


def _start_uploaded(audit_id: str, unit: UnitBaseline) -> None:
    if runner.live:
        runner.start(audit_id, unit)
    else:
        _reply(
            audit_id, "This server replays stored samples only; start it with --live to audit your own plant."
        )


def _parse_unit(text: str) -> UnitBaseline | None:
    try:
        return UnitBaseline.model_validate(json.loads(text))
    except (ValueError, ValidationError):
        return None


def _reply(audit_id: str, text: str, **extra) -> None:
    store.append(audit_id, {"type": "message", "role": "agent", "text": text, **extra})


def _session(audit_id: str, user: str) -> AuditSession:
    session = store.get(audit_id)
    # Someone else's audit is reported as missing, not forbidden, so ids can't be probed.
    if session is None or session.owner != user:
        raise HTTPException(404, "no such audit")
    return session
