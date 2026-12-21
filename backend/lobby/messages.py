"""Lobby chat messages, stored in the shared SQLite file."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from backend import db

RETENTION_DAYS = 7
HISTORY_LIMIT = 100

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_messages_by_created_at ON chat_messages (created_at);
"""


def _connect() -> sqlite3.Connection:
    return db.connect(_SCHEMA)


def _cutoff(now: datetime, days: int) -> str:
    return (now - timedelta(days=days)).isoformat()


def add_message(author: str, body: str, now: Optional[datetime] = None) -> dict[str, Any]:
    created_at = (now or datetime.now(timezone.utc)).isoformat()
    with closing(_connect()) as conn, conn:
        cursor = conn.execute(
            "INSERT INTO chat_messages (author, body, created_at) VALUES (?, ?, ?)",
            (author, body, created_at),
        )
        message_id = cursor.lastrowid
    return {"id": message_id, "author": author, "body": body, "created_at": created_at}


def recent_messages(
    limit: int = HISTORY_LIMIT, now: Optional[datetime] = None
) -> list[dict[str, Any]]:
    """Return the newest unexpired messages, oldest first."""
    cutoff = _cutoff(now or datetime.now(timezone.utc), RETENTION_DAYS)
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT id, author, body, created_at FROM chat_messages"
            " WHERE created_at >= ? ORDER BY id DESC LIMIT ?",
            (cutoff, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def delete_expired(now: Optional[datetime] = None) -> int:
    cutoff = _cutoff(now or datetime.now(timezone.utc), RETENTION_DAYS)
    with closing(_connect()) as conn, conn:
        return conn.execute("DELETE FROM chat_messages WHERE created_at < ?", (cutoff,)).rowcount


def delete_message(message_id: int) -> None:
    """Delete a message by its ID."""
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM chat_messages WHERE id = ?", (message_id,))
