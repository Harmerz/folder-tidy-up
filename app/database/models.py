"""SQLite schema + connection. PRD 16. Stdlib sqlite3."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from ..config.settings import app_data_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS scan_session (
    id            TEXT PRIMARY KEY,
    target_folder TEXT NOT NULL,
    output_root   TEXT NOT NULL,
    mode          TEXT,
    status        TEXT,
    started_at    TEXT,
    completed_at  TEXT,
    model_name    TEXT,
    llm_backend   TEXT,
    total_files   INTEGER DEFAULT 0,
    processed     INTEGER DEFAULT 0,
    failed        INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS operation (
    id             TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    operation_type TEXT NOT NULL,      -- move_and_rename | rename | move | mkdir
    source_path    TEXT,
    destination_path TEXT,
    status         TEXT,               -- completed | failed | reverted | skipped
    error_message  TEXT,
    executed_at    TEXT,
    reverted_at    TEXT,
    seq            INTEGER,
    FOREIGN KEY(session_id) REFERENCES scan_session(id)
);

-- PRD 16.5 - user rules (highest priority in the decision chain, PRD 10.23)
CREATE TABLE IF NOT EXISTS folder_rule (
    id             TEXT PRIMARY KEY,
    rule_name      TEXT,
    condition_type TEXT,               -- filename_contains | content_contains |
                                       -- extension_is | folder_is | never_move
    condition_value TEXT,
    destination    TEXT,
    priority       INTEGER DEFAULT 100,
    enabled        INTEGER DEFAULT 1,
    created_at     TEXT
);

-- PRD 16.6 - project / client memory
CREATE TABLE IF NOT EXISTS entity_memory (
    id             TEXT PRIMARY KEY,
    entity_type    TEXT,               -- project | client
    canonical_name TEXT,
    aliases        TEXT,               -- JSON list
    preferred_folder TEXT,
    hits           INTEGER DEFAULT 0,
    created_at     TEXT,
    updated_at     TEXT
);

-- PRD 16.7 - corrections the user made to a suggestion (PRD 10.25)
CREATE TABLE IF NOT EXISTS user_correction (
    id              TEXT PRIMARY KEY,
    source_path     TEXT,
    original_name   TEXT,
    suggested_name  TEXT,
    user_name       TEXT,
    suggested_dest  TEXT,
    user_dest       TEXT,
    correction_type TEXT,              -- name | destination | both
    created_at      TEXT
);
"""


def db_path() -> Path:
    return app_data_dir() / "history.db"


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn
