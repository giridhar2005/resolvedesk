"""SQLite unit of work for ticket changes, audit events and mock delivery."""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    seq INTEGER PRIMARY KEY,
    ticket_id TEXT UNIQUE NOT NULL,
    version INTEGER NOT NULL CHECK(version >= 1),
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    seq INTEGER PRIMARY KEY,
    ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
    event_type TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_by_ticket ON audit_events(ticket_id, seq);
CREATE TABLE IF NOT EXISTS mock_writes (
    seq INTEGER PRIMARY KEY,
    ticket_id TEXT UNIQUE NOT NULL REFERENCES tickets(ticket_id),
    reference TEXT UNIQUE NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    key TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    status INTEGER NOT NULL,
    response TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS immutable_event_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit records are append-only'); END;
CREATE TRIGGER IF NOT EXISTS immutable_event_delete BEFORE DELETE ON audit_events
BEGIN SELECT RAISE(ABORT, 'audit records are append-only'); END;
"""


def encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


class UnitOfWork:
    def __init__(self, connection):
        self.db = connection

    def next_ticket_id(self):
        seq = self.db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM tickets").fetchone()[0]
        return f"RD-{seq:04d}"

    def insert_ticket(self, ticket):
        self.db.execute(
            "INSERT INTO tickets(seq, ticket_id, version, payload) VALUES (?, ?, ?, ?)",
            (int(ticket["id"].removeprefix("RD-")), ticket["id"], ticket["version"], encode(ticket)),
        )

    def ticket(self, ticket_id):
        row = self.db.execute("SELECT payload FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def update_ticket(self, ticket):
        ticket["version"] += 1
        self.db.execute(
            "UPDATE tickets SET version = ?, payload = ? WHERE ticket_id = ?",
            (ticket["version"], encode(ticket), ticket["id"]),
        )

    def append_event(self, event):
        if "id" not in event:
            seq = self.db.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM audit_events").fetchone()[0]
            event["id"] = f"EVT-{seq:05d}"
        self.db.execute(
            "INSERT INTO audit_events(seq, ticket_id, event_type, payload) VALUES (?, ?, ?, ?)",
            (int(event["id"].removeprefix("EVT-")), event["ticket_id"], event["type"], encode(event)),
        )

    def append_write(self, entry):
        self.db.execute(
            "INSERT INTO mock_writes(ticket_id, reference, payload) VALUES (?, ?, ?)",
            (entry["ticket_id"], entry["reference"], encode(entry)),
        )

    def events(self, ticket_id=None):
        if ticket_id is None:
            rows = self.db.execute("SELECT payload FROM audit_events ORDER BY seq")
        else:
            rows = self.db.execute(
                "SELECT payload FROM audit_events WHERE ticket_id = ? ORDER BY seq", (ticket_id,),
            )
        return [json.loads(row[0]) for row in rows]

    def snapshot(self):
        return {
            "tickets": [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM tickets ORDER BY seq")],
            "audit": self.events(),
            "mock_writes": [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM mock_writes ORDER BY seq")],
        }

    def prior_request(self, key):
        return self.db.execute("SELECT fingerprint, status, response FROM requests WHERE key = ?", (key,)).fetchone()

    def remember_request(self, key, fingerprint, status, response):
        self.db.execute("INSERT INTO requests VALUES (?, ?, ?, ?)", (key, fingerprint, status, encode(response)))


class Store:
    def __init__(self, runtime_dir):
        self.directory = Path(runtime_dir)
        self.path = self.directory / "resolvedesk.sqlite3"

    def connect(self):
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def transaction(self, write=False):
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield UnitOfWork(connection)

    def initialize(self, seed):
        self.directory.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)
        with self.transaction(write=True) as work:
            version = work.db.execute("PRAGMA user_version").fetchone()[0]
            if version == 1:
                return
            if version != 0:
                raise ValueError(f"Unsupported ResolveDesk database version {version}.")
            legacy = self.directory / "state.json"
            if legacy.exists():
                self.import_legacy(work, json.loads(legacy.read_text(encoding="utf-8")))
            elif any((self.directory / name).exists() for name in ("audit.jsonl", "mock_ticket_system.jsonl")):
                raise ValueError("Legacy logs exist without state.json. Restore the snapshot or choose another runtime directory.")
            else:
                seed(work)
            work.db.execute("PRAGMA user_version = 1")

    def import_legacy(self, work, state):
        # Old builds could append a log before saving the snapshot. Refuse
        # divergent histories so an operator can reconcile the original files.
        for key, name in (("audit", "audit.jsonl"), ("mock_writes", "mock_ticket_system.jsonl")):
            path = self.directory / name
            if path.exists():
                records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
                if records != state[key]:
                    raise ValueError(f"{name} differs from state.json. Reconcile the legacy files before migrating.")
        for ticket in state["tickets"]:
            work.insert_ticket(dict(ticket, version=1))
        for event in state["audit"]:
            work.append_event(event)
        for entry in state["mock_writes"]:
            work.append_write(entry)
