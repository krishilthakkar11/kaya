from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class Store:
    """Immutable input snapshots and durable, minimal audit records."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS records (kind TEXT, id TEXT, body TEXT, digest TEXT, PRIMARY KEY(kind,id))")
            db.execute("CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, at TEXT, tool TEXT, status TEXT, details TEXT)")

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def put(self, kind: str, record_id: str, body: dict) -> bool:
        encoded = json.dumps(body, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        with self.connect() as db:
            prior = db.execute("SELECT digest FROM records WHERE kind=? AND id=?", (kind, record_id)).fetchone()
            if prior:
                if prior[0] != digest:
                    raise ValueError("This ID already has different content; use a new snapshot ID.")
                return False
            db.execute("INSERT INTO records VALUES (?,?,?,?)", (kind, record_id, encoded, digest))
        return True

    def get(self, kind: str, record_id: str) -> dict:
        body = self.find(kind, record_id)
        if body is None:
            raise ValueError(f"Unknown {kind} ID: {record_id}")
        return body

    def find(self, kind: str, record_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT body FROM records WHERE kind=? AND id=?", (kind, record_id)).fetchone()
        return json.loads(row[0]) if row else None

    def remember(self, kind: str, record_id: str, body: dict) -> dict:
        """Keep the first successful reading even if two workers finish concurrently."""
        encoded = json.dumps(body, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO records VALUES (?,?,?,?)", (kind, record_id, encoded, digest))
            row = db.execute("SELECT body FROM records WHERE kind=? AND id=?", (kind, record_id)).fetchone()
        return json.loads(row[0])

    def all(self, kind: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute("SELECT body FROM records WHERE kind=? ORDER BY id", (kind,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def log(self, tool: str, status: str, details: dict):
        with self.connect() as db:
            db.execute("INSERT INTO audit(at,tool,status,details) VALUES (?,?,?,?)", (
                datetime.now(timezone.utc).isoformat(), tool, status, json.dumps(details)))
