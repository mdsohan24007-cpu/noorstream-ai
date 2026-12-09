"""Durable job state, checkpoints and idempotency keys."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any


class StateStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _initialize(self) -> None:
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    content_key TEXT NOT NULL UNIQUE,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    output_json TEXT NOT NULL DEFAULT '{}',
                    error TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(job_id),
                    event_type TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS publications (
                    provider TEXT NOT NULL,
                    dedupe_id TEXT NOT NULL,
                    remote_id TEXT NOT NULL,
                    url TEXT,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(provider, dedupe_id)
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
            if "attempts" not in columns:
                db.execute("ALTER TABLE jobs ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0")

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_job(self, job_id: str, content_key: str, kind: str, payload: dict[str, Any]) -> bool:
        """Insert once. Return False if this content key has already been processed."""
        now = self._now()
        with self._connect() as db:
            cursor = db.execute(
                "INSERT OR IGNORE INTO jobs(job_id,content_key,kind,status,stage,payload_json,created_at,updated_at) "
                "VALUES(?,?,?,'queued','created',?,?,?)",
                (job_id, content_key, kind, json.dumps(payload, ensure_ascii=False), now, now),
            )
            if cursor.rowcount:
                db.execute("INSERT INTO events(job_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                           (job_id, "job_created", "{}", now))
            return cursor.rowcount == 1

    def checkpoint(self, job_id: str, stage: str, *, status: str = "running", output: dict[str, Any] | None = None) -> None:
        allowed = {"queued", "running", "blocked", "failed", "complete"}
        if status not in allowed:
            raise ValueError(f"Invalid job status: {status}")
        now = self._now()
        output_json = json.dumps(output or {}, ensure_ascii=False)
        with self._connect() as db:
            current = db.execute("SELECT output_json FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if current is None:
                raise KeyError(f"Unknown job: {job_id}")
            merged_output = json.loads(current["output_json"])
            merged_output.update(output or {})
            output_json = json.dumps(merged_output, ensure_ascii=False)
            cursor = db.execute("UPDATE jobs SET stage=?,status=?,output_json=?,updated_at=? WHERE job_id=?",
                                (stage, status, output_json, now, job_id))
            if not cursor.rowcount:
                raise KeyError(f"Unknown job: {job_id}")
            db.execute("INSERT INTO events(job_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                       (job_id, "checkpoint", json.dumps({"stage": stage, "status": status}, ensure_ascii=False), now))

    def claim_job(self, job_id: str, *, max_attempts: int = 3) -> bool:
        """Atomically claim a queued/failed job once; return False after retries are exhausted."""
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        now = self._now()
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE jobs SET status='running',stage='production_started',attempts=attempts+1,error=NULL,updated_at=? "
                "WHERE job_id=? AND status IN ('queued','failed') AND attempts < ?",
                (now, job_id, max_attempts),
            )
            if cursor.rowcount:
                db.execute("INSERT INTO events(job_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                           (job_id, "job_claimed", "{}", now))
            return cursor.rowcount == 1

    def recover_stale_jobs(self, before: datetime, *, kind: str) -> list[str]:
        """Quarantine stale running jobs of one kind; never retry them automatically."""
        if before.tzinfo is None or before.utcoffset() is None:
            raise ValueError("before must be timezone-aware")
        if not kind.strip():
            raise ValueError("kind is required")
        cutoff = before.astimezone(timezone.utc).isoformat()
        now = self._now()
        recovered: list[str] = []
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT job_id,stage FROM jobs WHERE status='running' AND kind=? AND updated_at < ? "
                "ORDER BY updated_at,job_id",
                (kind, cutoff),
            ).fetchall()
            for row in rows:
                cursor = db.execute(
                    "UPDATE jobs SET status='blocked',stage='worker_lease_expired',"
                    "error='Worker lease expired; inspect artifacts before retry',updated_at=? "
                    "WHERE job_id=? AND status='running' AND kind=? AND updated_at < ?",
                    (now, row["job_id"], kind, cutoff),
                )
                if cursor.rowcount:
                    recovered.append(row["job_id"])
                    db.execute(
                        "INSERT INTO events(job_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                        (row["job_id"], "stale_job_quarantined",
                         json.dumps({"previous_stage": row["stage"], "kind": kind}, ensure_ascii=False), now),
                    )
        return recovered

    def requeue_blocked_job(self, job_id: str, *, operator_confirmed: bool,
                            max_attempts: int = 3) -> bool:
        """Make a quarantined job retryable only after an explicit artifact review."""
        if not operator_confirmed:
            raise ValueError("Manual artifact review confirmation is required before retry")
        if max_attempts < 1:
            raise ValueError("max_attempts must be positive")
        now = self._now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                "UPDATE jobs SET status='failed',stage='manual_retry_approved',error=NULL,updated_at=? "
                "WHERE job_id=? AND status='blocked' AND attempts < ?",
                (now, job_id, max_attempts),
            )
            if cursor.rowcount:
                db.execute(
                    "INSERT INTO events(job_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                    (job_id, "manual_retry_approved", json.dumps({"attempts_limit": max_attempts}), now),
                )
            return cursor.rowcount == 1

    def fail(self, job_id: str, stage: str, error: str) -> None:
        """Record sanitized error text; callers must redact provider responses and secrets."""
        now = self._now()
        with self._connect() as db:
            cursor = db.execute("UPDATE jobs SET stage=?,status='failed',error=?,updated_at=? WHERE job_id=?",
                                (stage, error[:1000], now, job_id))
            if not cursor.rowcount:
                raise KeyError(f"Unknown job: {job_id}")
            db.execute("INSERT INTO events(job_id,event_type,details_json,created_at) VALUES(?,?,?,?)",
                       (job_id, "job_failed", json.dumps({"stage": stage}, ensure_ascii=False), now))

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["payload"] = json.loads(result.pop("payload_json"))
        result["output"] = json.loads(result.pop("output_json"))
        return result

    def list_jobs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("SELECT job_id,content_key,kind,status,stage,error,attempts,created_at,updated_at "
                              "FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def get(self, provider: str, dedupe_id: str):
        """Load a previously confirmed platform publication for adapter idempotency."""
        from .publishing import PublishResult
        with self._connect() as db:
            row = db.execute("SELECT remote_id,url FROM publications WHERE provider=? AND dedupe_id=?",
                             (provider, dedupe_id)).fetchone()
        return PublishResult(provider, row["remote_id"], row["url"]) if row else None

    def put(self, provider: str, dedupe_id: str, result) -> None:
        """Persist a successful upload result; refuse conflicting IDs for one dedupe key."""
        if not provider.strip() or not dedupe_id.strip() or not result.remote_id.strip():
            raise ValueError("provider, dedupe_id, and remote_id are required")
        now = self._now()
        with self._connect() as db:
            db.execute("INSERT OR IGNORE INTO publications(provider,dedupe_id,remote_id,url,created_at) VALUES(?,?,?,?,?)",
                       (provider, dedupe_id, result.remote_id, result.url, now))
            row = db.execute("SELECT remote_id,url FROM publications WHERE provider=? AND dedupe_id=?",
                             (provider, dedupe_id)).fetchone()
            if row["remote_id"] != result.remote_id or row["url"] != result.url:
                raise ValueError("Conflicting publication result for an existing idempotency key")
