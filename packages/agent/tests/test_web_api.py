"""The web app's backend: audit sessions, chat, the event stream, replays, and the agent asking the
user a question mid-run. All offline: replays of stored samples and a scripted model."""

import json
import time

import pytest
from agent import api
from agent.core import AuditRun
from agent.events import AuditStopped, summarize
from agent.replay import seed_demo_audits
from agent.runner import Control, GuardedLLM, Runner, parse_answer
from agent.sessions import SessionStore
from contracts import CaseChunk, UnitBaseline
from fastapi.testclient import TestClient
from shared import ChatTurn, ScriptedLLMClient, ToolCall

AUTH: dict[str, str] = {}
UNIT = UnitBaseline.model_validate(
    {
        "unit_name": "Scripted oil mill",
        "sector": "edible_oil",
        "cluster": "test",
        "equipment": [
            {
                "name": "Expeller motor",
                "type": "motor",
                "nameplate_kw": 37.0,
                "operating_hours_per_year": 3000.0,
            }
        ],
        "tariffs": [{"utility": "JVVNL", "energy_rate_per_kwh": 7.5}],
        "spot_readings": [
            {"parameter": "motor efficiency", "value": 83.0, "unit": "%"},
            {"parameter": "quoted IE3 efficiency", "value": 93.6, "unit": "%"},
        ],
    }
)
CASE = CaseChunk(
    chunk_id="dpr-motor-1", text="IE3 motor case", source_id="dpr-motor-1", source_type="dpr", cluster="x",
    technology="efficient_motor",
)  # fmt: skip


def _call(tool: str, **arguments) -> ToolCall:
    return ToolCall(id=tool, name=tool, arguments=arguments)


def _scripted_audit(unit, on_event, answerer, control):
    turns = [
        ChatTurn(tool_calls=[_call("search_cases", query="IE3 motor")]),
        ChatTurn(tool_calls=[_call("ask_user", questions=["What is the expeller motor's load?"])]),
        ChatTurn(
            content="Running the motor calculator with your load reading.",
            tool_calls=[
                _call(
                    "run_calculator",
                    name="efficient_motor",
                    inputs={
                        "rated_kw": 0,
                        "load_factor_pct": 0,
                        "baseline_efficiency_pct": 0,
                        "target_efficiency_pct": 0,
                        "operating_hours_per_year": 0,
                        "energy_rate_per_kwh": 0,
                    },  # fmt: skip
                    input_sources={
                        "rated_kw": "unit:equipment[0].nameplate_kw",
                        "load_factor_pct": "unit:spot_readings[2].value",
                        "baseline_efficiency_pct": "unit:spot_readings[0].value",
                        "target_efficiency_pct": "unit:spot_readings[1].value",
                        "operating_hours_per_year": "unit:equipment[0].operating_hours_per_year",
                        "energy_rate_per_kwh": "unit:tariffs[0].energy_rate_per_kwh",
                    },
                )
            ],
        ),
        ChatTurn(
            tool_calls=[
                _call(
                    "propose_measure",
                    title="IE3 expeller motor",
                    family="efficient_motor",
                    description="Replace the expeller motor.",
                    calculation_run="run1",
                    cited_cases=["dpr-motor-1"],
                )  # fmt: skip
            ]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
    ]
    return AuditRun(
        unit,
        llm=GuardedLLM(ScriptedLLMClient(turns), control),
        search=lambda *a, **k: [CASE],
        get_case=lambda _: None,
        answerer=answerer,
        on_event=on_event,
    )


@pytest.fixture
def client(tmp_path, monkeypatch):
    def use(audit_fn=None, delay=0.0, reader=None):
        store = api._open_store(tmp_path / "audits.db")
        monkeypatch.setattr(api, "store", store)
        monkeypatch.setattr(api, "runner", Runner(store, audit_fn, replay_delay=delay, reader=reader))
        c = TestClient(api.app)
        token = c.post("/login", json={"username": "admin", "password": "admin"}).json()["token"]
        AUTH["Authorization"] = f"Bearer {token}"
        return c

    return use


def _events(client, audit_id):
    response = client.get(f"/audits/{audit_id}/stream", headers=AUTH)
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: {"type')]


def _wait_for_event(client, audit_id, kind):
    for _ in range(300):
        if any(e["type"] == kind for e in client.get(f"/audits/{audit_id}", headers=AUTH).json()["events"]):
            return
        time.sleep(0.02)
    raise AssertionError(f"no {kind} event")


def _wait_for(client, audit_id, status):
    for _ in range(200):
        if client.get(f"/audits/{audit_id}", headers=AUTH).json()["status"] == status:
            return
        time.sleep(0.02)
    raise AssertionError(f"audit never reached {status}")


def test_login_and_auth(client):
    c = client()
    assert c.post("/login", json={"username": "admin", "password": "nope"}).status_code == 401
    token = c.post("/login", json={"username": "admin", "password": "admin"}).json()["token"]
    assert len(token) > 20 and token != AUTH["Authorization"].split()[1]  # a fresh token per login
    assert c.get("/audits").status_code == 401
    assert c.get("/audits", headers={"Authorization": "Bearer nope"}).status_code == 401
    c.post("/logout", headers={"Authorization": f"Bearer {token}"})
    assert c.get("/audits", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_audits_belong_to_their_owner(client):
    c = client()
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    api.store.add_user("asha", "pw")
    other = {"Authorization": "Bearer " + api.store.login("asha", "pw")}
    assert c.get("/audits", headers=other).json() == []
    assert c.get(f"/audits/{audit_id}", headers=other).status_code == 404
    assert c.delete(f"/audits/{audit_id}", headers=other).status_code == 404


def test_create_list_rename_delete(client):
    c = client()
    created = c.post("/audits", json={"name": "Oil mill"}, headers=AUTH).json()
    assert created["events"][0]["role"] == "agent" and created["events"][0]["options"]
    c.patch(f"/audits/{created['id']}", json={"name": "Alwar oil mill"}, headers=AUTH)
    # The demo audits seeded for admin follow; the most recently touched audit comes first.
    assert c.get("/audits", headers=AUTH).json()[0]["name"] == "Alwar oil mill"
    assert c.delete(f"/audits/{created['id']}", headers=AUTH).json() == {"deleted": True}
    assert "Alwar oil mill" not in [a["name"] for a in c.get("/audits", headers=AUTH).json()]
    assert c.get(f"/audits/{created['id']}", headers=AUTH).status_code == 404
    assert c.get("/audits/..%2Fetc", headers=AUTH).status_code == 404


def test_stop_keeps_the_measures_so_far(client):
    c = client(delay=0.05)
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    c.post(f"/audits/{audit_id}/messages", json={"sample": "brass-foundry"}, headers=AUTH)
    _wait_for_event(c, audit_id, "measure")
    assert c.post(f"/audits/{audit_id}/stop", headers=AUTH).json() == {"stopping": True}
    api.runner.wait(audit_id)
    audit = c.get(f"/audits/{audit_id}", headers=AUTH).json()
    assert audit["status"] == "stopped"
    assert any(e["type"] == "measure" for e in audit["events"])
    assert not any(e["type"] == "report" for e in audit["events"])
    assert "Stopped at your request" in audit["events"][-1]["text"]


def test_spend_cap_stops_a_live_audit():
    control = Control(cost_cap_usd=0.01)
    llm = ScriptedLLMClient([ChatTurn(content="x")])
    llm.total_cost_usd = 0.02
    with pytest.raises(AuditStopped, match="spend cap"):
        GuardedLLM(llm, control).chat([], [])


def test_restart_marks_running_audits_stopped(tmp_path):
    store = api._open_store(tmp_path / "a.db")
    audit_id = store.create("x", "admin").id
    store.set_status(audit_id, "running")
    reopened = api._open_store(tmp_path / "a.db")
    assert reopened.get(audit_id).status == "stopped"
    assert reopened.login("admin", "admin")


def test_report_html_and_pdf(client):
    c = client()
    audit_id = c.post("/audits", json={"name": "Brass foundry"}, headers=AUTH).json()["id"]
    c.post(f"/audits/{audit_id}/messages", json={"sample": "brass-foundry"}, headers=AUTH)
    api.runner.wait(audit_id)
    html = c.get(f"/audits/{audit_id}/report.html", headers=AUTH).text
    report = api.samples["brass-foundry"].report
    assert all(m.title in html for m in report.measures)
    assert "₹57,130/yr" in html  # the first measure's saving, in rupees with its unit
    pdf = pytest.importorskip("weasyprint") and c.get(f"/audits/{audit_id}/report.pdf", headers=AUTH)
    assert pdf.content.startswith(b"%PDF") and "Brass-foundry" in pdf.headers["content-disposition"]


def test_replayed_sample_streams_steps_then_measures(client):
    c = client()
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    c.post(f"/audits/{audit_id}/messages", json={"sample": "brass-foundry"}, headers=AUTH)
    api.runner.wait(audit_id)
    events = _events(c, audit_id)
    kinds = [e["type"] for e in events]
    assert kinds[:3] == ["message", "message", "baseline"]
    assert kinds[-1] == "report"
    measures = [e["measure"] for e in events if e["type"] == "measure"]
    report = events[-1]["report"]
    assert [m["title"] for m in measures] == [m["title"] for m in report["measures"]]
    # Each measure's calculator run is streamed before the measure itself.
    first_measure = kinds.index("measure")
    assert any(e["type"] == "step" and e["tool"] == "run_calculator" for e in events[:first_measure])
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert c.get("/audits", headers=AUTH).json()[0]["measure_count"] == len(measures)


def test_stream_resumes_after_a_seq(client):
    c = client()
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    c.post(f"/audits/{audit_id}/messages", json={"sample": "dairy"}, headers=AUTH)
    api.runner.wait(audit_id)
    response = c.get(f"/audits/{audit_id}/stream?after=3", headers=AUTH)
    seqs = [json.loads(x[6:])["seq"] for x in response.text.splitlines() if x.startswith('data: {"type')]
    assert seqs[0] == 4


def test_upload_is_kept_and_shown(client):
    c = client()
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    c.post(
        f"/audits/{audit_id}/uploads", files={"file": ("bills.csv", b"month,kwh\nJan,100\n")}, headers=AUTH
    )
    events = c.get(f"/audits/{audit_id}", headers=AUTH).json()["events"]
    assert events[-2] == {**events[-2], "type": "upload", "filename": "bills.csv", "size": 18}


def test_live_audit_asks_the_user_and_uses_the_answer(client):
    c = client(_scripted_audit)
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    c.post(f"/audits/{audit_id}/uploads", files={"file": ("unit.json", UNIT.model_dump_json())}, headers=AUTH)
    _wait_for(c, audit_id, "waiting")
    question = c.get(f"/audits/{audit_id}", headers=AUTH).json()["events"][-1]
    assert question == {**question, "type": "question", "questions": ["What is the expeller motor's load?"]}

    c.post(f"/audits/{audit_id}/messages", json={"text": "expeller motor load: 75 %"}, headers=AUTH)
    api.runner.wait(audit_id)
    events = _events(c, audit_id)
    steps = [e for e in events if e["type"] == "step"]
    assert [s["tool"] for s in steps] == [
        "search_cases",
        "ask_user",
        "run_calculator",
        "propose_measure",
        "finish",
    ]
    assert steps[2]["ok"] and steps[2]["summary"].startswith("Running efficient_motor (run1) → ₹")
    assert any(e["type"] == "message" and e["text"].startswith("Running the motor") for e in events)
    (measure,) = [e["measure"] for e in events if e["type"] == "measure"]
    assert measure["confidence"] == "calculated"
    assert measure["calculation"]["inputs"]["load_factor_pct"] == 75.0
    assert c.get(f"/audits/{audit_id}", headers=AUTH).json()["status"] == "done"


def test_calculator_units(client):
    units = client().get("/calculators", headers=AUTH).json()
    assert units["efficient_motor"]["rated_kw"] == "kW"


def test_typed_description_becomes_a_draft_to_confirm_then_an_audit(client):
    # The reader reads the description into UNIT, then the owner's reply to the agent's question.
    completions = [
        UNIT.model_dump_json(),
        '{"readings": [{"parameter": "expeller motor load", "value": 75, "unit": "%"}]}',
    ]
    scripted = ScriptedLLMClient([], completions)
    c = client(_scripted_audit, reader=lambda: scripted)
    audit_id = c.post("/audits", json={"name": "Oil mill"}, headers=AUTH).json()["id"]
    text = "Expeller motor 37 kW, 3000 h/yr, JVVNL tariff Rs 7.5/kWh. Motor efficiency 83%, IE3 quote 93.6%."
    c.post(f"/audits/{audit_id}/messages", json={"text": text}, headers=AUTH)
    _wait_for(c, audit_id, "confirming")
    draft = c.get(f"/audits/{audit_id}", headers=AUTH).json()["events"][-1]
    assert draft["type"] == "baseline" and draft["draft"] and draft["unverified"] == []

    c.post(f"/audits/{audit_id}/start", headers=AUTH)
    _wait_for(c, audit_id, "waiting")
    c.post(f"/audits/{audit_id}/messages", json={"text": "It runs at about 75% load."}, headers=AUTH)
    api.runner.wait(audit_id)
    (measure,) = [e["measure"] for e in _events(c, audit_id) if e["type"] == "measure"]
    assert measure["calculation"]["inputs"]["load_factor_pct"] == 75.0
    html = c.get(f"/audits/{audit_id}/report.html", headers=AUTH).text
    assert "It runs at about 75% load." in html  # the answer is listed in the report


def test_replay_server_says_it_cannot_read_data(client):
    c = client()
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    c.post(f"/audits/{audit_id}/messages", json={"text": "an oil mill in Alwar"}, headers=AUTH)
    last = c.get(f"/audits/{audit_id}", headers=AUTH).json()["events"][-1]
    assert "--live" in last["text"] and last["options"]


def _revisable_audit(unit, on_event, answerer, control):
    turns = [
        ChatTurn(tool_calls=[_call("search_cases", query="IE3 motor")]),
        ChatTurn(
            tool_calls=[
                _call(
                    "propose_indicative",
                    title="IE3 motor",
                    family="efficient_motor",
                    description="Replace it.",
                    cited_cases=["dpr-motor-1"],
                    data_needed=["load"],
                    equipment="Expeller motor",
                )  # fmt: skip
            ]
        ),
        ChatTurn(tool_calls=[_call("finish")]),
        ChatTurn(tool_calls=[_call("withdraw_measure", title="IE3 motor", reason="already IE3")]),
        ChatTurn(tool_calls=[_call("finish")]),
    ]
    llm = GuardedLLM(ScriptedLLMClient(turns), control)
    return AuditRun(
        unit, llm=llm, search=lambda *a, **k: [CASE], get_case=lambda _: None, answerer=answerer,
        on_event=on_event, interactive=True,
    )  # fmt: skip


def test_finished_live_audit_can_be_revised(client):
    c = client(_revisable_audit)
    audit_id = c.post("/audits", json={}, headers=AUTH).json()["id"]
    c.post(f"/audits/{audit_id}/uploads", files={"file": ("unit.json", UNIT.model_dump_json())}, headers=AUTH)
    api.runner.wait(audit_id)
    assert c.get(f"/audits/{audit_id}", headers=AUTH).json()["status"] == "done"
    c.post(f"/audits/{audit_id}/messages", json={"text": "That motor is already IE3."}, headers=AUTH)
    api.runner.wait(audit_id)
    events = _events(c, audit_id)
    assert {"type": "withdrawn", "title": "IE3 motor"}.items() <= next(
        e for e in events if e["type"] == "withdrawn"
    ).items()
    reports = [e["report"] for e in events if e["type"] == "report"]
    assert len(reports) == 2 and reports[-1]["measures"] == []
    assert c.get("/audits", headers=AUTH).json()[0]["measure_count"] == 0


def test_parse_answer():
    readings = parse_answer("motor load: 75 %\nhours = 6,000 h/yr; I don't know the tariff")
    assert [(r.parameter, r.value, r.unit) for r in readings] == [
        ("motor load", 75.0, "%"),
        ("hours", 6000.0, "h/yr"),
    ]


def test_failed_step_summary():
    assert (
        summarize("get_case", {"case_id": "x"}, {"error": "search first"})
        == "Reading a case failed: search first"
    )


def test_demo_audits_are_seeded_once_each_as_finished_audits_and_ask_shows_its_questions(tmp_path):
    store = SessionStore(tmp_path / "audits.db")
    seed_demo_audits(store, "admin")
    seed_demo_audits(store, "admin")
    audits = store.list_for("admin")
    assert sorted(a.name.split(":")[0] for a in audits) == ["Ask mode", "Full mode", "Spec mode"]
    assert all(a.status == "done" for a in audits)
    ask = next(a for a in audits if a.name.startswith("Ask mode"))
    kinds = [e["type"] for e in ask.events]
    assert kinds.index("question") < kinds.index("measure") < kinds.index("report")
