"""Shared SQLite file for job records and lobby messages.

SQLite needs a single server instance with a persistent disk.
"""

import os
import sqlite3
from pathlib import Path

# The name predates the lobby; kept so existing setups keep working.
DB_PATH_ENV_VAR = "JOBS_DB_PATH"
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "jobs.db"


def connect(schema: str) -> sqlite3.Connection:
    """Open the database, creating the file and the given tables if needed."""
    path = Path(os.environ.get(DB_PATH_ENV_VAR, DEFAULT_DB_PATH))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.executescript(schema)
    return conn
