"""Persistent job records that stop duplicate agent runs for the same ticket.

Uses SQLite, so the server must run as a single instance with a persistent disk.
"""

import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from typing import Any, Optional

from backend import db

logger = logging.getLogger(__name__)

RUNNING = "running"
SUCCEEDED = "succeeded"
NO_CHANGES = "no_changes"
FAILED = "failed"
INTERRUPTED = "interrupted"

# A ticket can't start a new job while one is running or after one opened a PR.
_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue_key TEXT NOT NULL,
    repo_url TEXT NOT NULL,
    base_branch TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER,
    pr_url TEXT,
    error TEXT,
    jira_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_one_blocking_per_ticket
    ON jobs (issue_key, repo_url, base_branch)
    WHERE status IN ('{RUNNING}', '{SUCCEEDED}');
CREATE INDEX IF NOT EXISTS jobs_by_issue ON jobs (issue_key, id);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    conn = db.connect(_SCHEMA)
    # Databases created before Jira reporting lack this column.
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
    if "jira_error" not in columns:
        with conn:
            conn.execute("ALTER TABLE jobs ADD COLUMN jira_error TEXT")
    return conn


def claim(issue_key: str, repo_url: str, base_branch: str) -> Optional[int]:
    """Record a running job and return its id, or None if the ticket is blocked."""
    now = _now()
    try:
        with closing(_connect()) as conn, conn:
            cursor = conn.execute(
                "INSERT INTO jobs (issue_key, repo_url, base_branch, status, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (issue_key, repo_url, base_branch, RUNNING, now, now),
            )
            return cursor.lastrowid
    except sqlite3.IntegrityError:
        return None


def finish(
    job_id: int,
    status: str,
    *,
    attempts: Optional[int] = None,
    pr_url: Optional[str] = None,
    error: Optional[str] = None,
    jira_error: Optional[str] = None,
) -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            "UPDATE jobs SET status = ?, attempts = ?, pr_url = ?, error = ?, jira_error = ?,"
            " updated_at = ? WHERE id = ?",
            (status, attempts, pr_url, error, jira_error, _now(), job_id),
        )


def latest(issue_key: str) -> Optional[dict[str, Any]]:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM jobs WHERE issue_key = ? ORDER BY id DESC LIMIT 1", (issue_key,)
        ).fetchone()
    return dict(row) if row else None


def recover_interrupted() -> int:
    """Mark jobs left running by a previous server process so they can be retried."""
    with closing(_connect()) as conn, conn:
        count = conn.execute(
            "UPDATE jobs SET status = ?, error = ?, updated_at = ? WHERE status = ?",
            (INTERRUPTED, "Server restarted before the job finished", _now(), RUNNING),
        ).rowcount
    if count:
        logger.warning("Marked %d unfinished job(s) as interrupted", count)
    return count
