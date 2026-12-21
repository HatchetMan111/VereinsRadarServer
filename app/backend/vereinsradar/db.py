"""SQLite-Anbindung, Schema und Settings-Helfer."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    kind TEXT NOT NULL,
    status INTEGER,
    duration_ms INTEGER,
    detail TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_requests_ts ON api_requests(ts);

CREATE TABLE IF NOT EXISTS search_queries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cache_key TEXT NOT NULL,
    params_json TEXT NOT NULL,
    total_count INTEGER NOT NULL DEFAULT 0,
    truncated INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'portal'
);
CREATE INDEX IF NOT EXISTS idx_search_queries_key ON search_queries(cache_key, fetched_at);

CREATE TABLE IF NOT EXISTS vereine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    seat TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT '',
    court TEXT NOT NULL DEFAULT '',
    register_number TEXT NOT NULL DEFAULT '',
    register_type TEXT NOT NULL DEFAULT 'VR',
    status TEXT NOT NULL DEFAULT '',
    documents_json TEXT NOT NULL DEFAULT '[]',
    history_json TEXT NOT NULL DEFAULT '[]',
    source_url TEXT NOT NULL DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 0,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    last_changed TEXT
);
CREATE INDEX IF NOT EXISTS idx_vereine_state ON vereine(state);
CREATE INDEX IF NOT EXISTS idx_vereine_court ON vereine(court);

CREATE TABLE IF NOT EXISTS search_results (
    query_id INTEGER NOT NULL,
    verein_id INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    PRIMARY KEY (query_id, verein_id),
    FOREIGN KEY (query_id) REFERENCES search_queries(id) ON DELETE CASCADE,
    FOREIGN KEY (verein_id) REFERENCES vereine(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS verein_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    verein_id INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    fields_hash TEXT NOT NULL,
    fields_json TEXT NOT NULL,
    FOREIGN KEY (verein_id) REFERENCES vereine(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_snapshots_verein ON verein_snapshots(verein_id, fetched_at);

CREATE TABLE IF NOT EXISTS watchlist (
    verein_id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    last_checked_at TEXT,
    next_check_at TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (verein_id) REFERENCES vereine(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    verein_id INTEGER NOT NULL,
    detected_at TEXT NOT NULL,
    change_type TEXT NOT NULL,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    acknowledged INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (verein_id) REFERENCES vereine(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_changes_verein ON changes(verein_id, detected_at);

CREATE TABLE IF NOT EXISTS notes (
    verein_id INTEGER PRIMARY KEY,
    note TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    FOREIGN KEY (verein_id) REFERENCES vereine(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS search_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    q TEXT NOT NULL DEFAULT '',
    params_json TEXT NOT NULL DEFAULT '{}',
    cached INTEGER NOT NULL DEFAULT 0,
    result_count INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'user'
);
CREATE INDEX IF NOT EXISTS idx_search_events_ts ON search_events(ts);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verein_details (
    verein_id INTEGER PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'SI',
    filename TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (verein_id) REFERENCES vereine(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS zufi_cache (
    cache_key TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def get_conn(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or config.DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_conn(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | Path | None = None) -> None:
    with db(db_path) as conn:
        conn.executescript(SCHEMA)
        defaults = {
            "quota_per_hour": str(config.DEFAULT_QUOTA_PER_HOUR),
            "cache_ttl_hours": str(config.DEFAULT_CACHE_TTL_HOURS),
            "watch_interval_hours": str(config.DEFAULT_WATCH_INTERVAL_HOURS),
            "demo_seeded": "0",
        }
        for key, value in defaults.items():
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def get_int_setting(conn: sqlite3.Connection, key: str, default: int) -> int:
    try:
        return int(get_setting(conn, key, str(default)) or default)
    except (TypeError, ValueError):
        return default


def load_json(text: str | None, fallback: Any) -> Any:
    try:
        return json.loads(text) if text else fallback
    except (TypeError, ValueError):
        return fallback
