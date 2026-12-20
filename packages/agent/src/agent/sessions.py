"""Users, logins and audit sessions for the web app, in one SQLite file.

An audit is its name, owner, status and the ordered list of events the chat shows. The app rebuilds
the chat and the measures panel from the events, so they are the only audit state kept.
"""

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

Status = Literal["new", "reading", "confirming", "running", "waiting", "done", "stopped", "error"]
TOKEN_TTL_S = 7 * 24 * 3600

SCHEMA = """
create table if not exists users (username text primary key, salt blob not null, hash blob not null);
create table if not exists tokens (token text primary key, username text not null, expires real not null);
create table if not exists audits (
    id text primary key, owner text not null, name text not null, status text not null,
    created_at real not null, updated_at real not null
);
create table if not exists events (
    audit_id text not null references audits(id) on delete cascade, seq integer not null, body text not null,
    primary key (audit_id, seq)
);
"""


class AuditSession(BaseModel):
    id: str
    owner: str
    name: str
    created_at: float
    updated_at: float
    status: Status = "new"
    events: list[dict[str, Any]] = Field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        measures = {e["measure"]["title"]: e["measure"] for e in self.events if e["type"] == "measure"}
        if report := next((e["report"] for e in reversed(self.events) if e["type"] == "report"), None):
            measures = {m["title"]: m for m in report["measures"]}
        quantified = [m for m in measures.values() if m.get("confidence") in ("calculated", "estimated")]
        return {
            **self.model_dump(exclude={"events"}),
            "measure_count": len(measures),
            "annual_savings": sum(m.get("annual_savings_value") or 0 for m in quantified),
        }


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


class SessionStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # One connection shared across the API's threads, serialised by the lock.
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("pragma foreign_keys = on")
        self._db.executescript(SCHEMA)
        self._lock = threading.RLock()

    # --- users and logins ---

    def add_user(self, username: str, password: str) -> None:
        salt = secrets.token_bytes(16)
        with self._lock:
            self._db.execute(
                "insert or replace into users values (?, ?, ?)", (username, salt, _hash(password, salt))
            )

    def has_users(self) -> bool:
        with self._lock:
            return self._db.execute("select 1 from users limit 1").fetchone() is not None

    def login(self, username: str, password: str) -> str | None:
        with self._lock:
            row = self._db.execute("select salt, hash from users where username = ?", (username,)).fetchone()
            if row is None or not hmac.compare_digest(_hash(password, row[0]), row[1]):
                return None
            token = secrets.token_urlsafe(32)
            self._db.execute(
                "insert into tokens values (?, ?, ?)", (token, username, time.time() + TOKEN_TTL_S)
            )
            return token

    def user_for(self, token: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "select username from tokens where token = ? and expires > ?", (token, time.time())
            ).fetchone()
        return row[0] if row else None

    def logout(self, token: str) -> None:
        with self._lock:
            self._db.execute("delete from tokens where token = ?", (token,))

    # --- audits ---

    def create(self, name: str, owner: str) -> AuditSession:
        now = time.time()
        session = AuditSession(
            id=uuid.uuid4().hex[:12], owner=owner, name=name, created_at=now, updated_at=now
        )
        with self._lock:
            self._db.execute(
                "insert into audits values (?, ?, ?, ?, ?, ?)", (session.id, owner, name, "new", now, now)
            )
        return session

    def list_for(self, owner: str) -> list[AuditSession]:
        with self._lock:
            ids = [
                r[0]
                for r in self._db.execute(
                    "select id from audits where owner = ? order by updated_at desc", (owner,)
                )
            ]
        return [s for i in ids if (s := self.get(i))]

    def get(self, audit_id: str, after: int = -1) -> AuditSession | None:
        with self._lock:
            row = self._db.execute(
                "select id, owner, name, status, created_at, updated_at from audits where id = ?", (audit_id,)
            ).fetchone()
            if row is None:
                return None
            events = [
                json.loads(r[0])
                for r in self._db.execute(
                    "select body from events where audit_id = ? and seq > ? order by seq", (audit_id, after)
                )
            ]
        keys = ("id", "owner", "name", "status", "created_at", "updated_at")
        return AuditSession(**dict(zip(keys, row, strict=True)), events=events)

    def delete(self, audit_id: str) -> bool:
        with self._lock:
            return self._db.execute("delete from audits where id = ?", (audit_id,)).rowcount > 0

    def rename(self, audit_id: str, name: str) -> None:
        self._touch(audit_id, "name = ?", name)

    def set_status(self, audit_id: str, status: Status) -> None:
        self._touch(audit_id, "status = ?", status)

    def append(self, audit_id: str, event: dict[str, Any]) -> None:
        """Adds an event, numbered by its position so a stream can resume after the last one it sent.
        An audit deleted while it was still running drops the event."""
        with self._lock:
            if not self._db.execute("select 1 from audits where id = ?", (audit_id,)).fetchone():
                return
            (seq,) = self._db.execute(
                "select coalesce(max(seq), -1) + 1 from events where audit_id = ?", (audit_id,)
            ).fetchone()
            body = json.dumps({**event, "seq": seq, "ts": time.time()}, default=str)
            self._db.execute("insert into events values (?, ?, ?)", (audit_id, seq, body))
            self._db.execute("update audits set updated_at = ? where id = ?", (time.time(), audit_id))

    def interrupted(self) -> list[str]:
        """Audits a restart cut off mid-run: their threads are gone, so they can't be waiting or running."""
        with self._lock:
            return [
                r[0] for r in self._db.execute("select id from audits where status in ('running', 'waiting')")
            ]

    def _touch(self, audit_id: str, assignment: str, value: Any) -> None:
        with self._lock:
            self._db.execute(
                f"update audits set {assignment}, updated_at = ? where id = ?", (value, time.time(), audit_id)
            )
