"""SQLite database layer for metadata, chunks, chats, evaluations, and local graph fallback."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from app.core.config import get_settings

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS repositories (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL,          -- 'zip' | 'github'
    source_url TEXT DEFAULT '',
    local_path TEXT NOT NULL,
    default_branch TEXT DEFAULT '',
    description TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'queued', -- queued | indexing | completed | failed
    progress INTEGER NOT NULL DEFAULT 0,
    stage TEXT DEFAULT 'Queued',
    error_message TEXT DEFAULT '',
    total_files INTEGER NOT NULL DEFAULT 0,
    total_lines INTEGER NOT NULL DEFAULT 0,
    total_chunks INTEGER NOT NULL DEFAULT 0,
    total_functions INTEGER NOT NULL DEFAULT 0,
    total_classes INTEGER NOT NULL DEFAULT 0,
    graph_nodes INTEGER NOT NULL DEFAULT 0,
    graph_edges INTEGER NOT NULL DEFAULT 0,
    languages_json TEXT NOT NULL DEFAULT '{}',
    github_meta_json TEXT NOT NULL DEFAULT '{}',
    embedding_model TEXT DEFAULT '',
    graph_backend TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    indexed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_repos_session ON repositories(session_id);

CREATE TABLE IF NOT EXISTS files (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    path TEXT NOT NULL,
    language TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    line_count INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    imports_json TEXT NOT NULL DEFAULT '[]',
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_files_repo ON files(repo_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_files_repo_path ON files(repo_id, path);

CREATE TABLE IF NOT EXISTS symbols (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    file_path TEXT NOT NULL,
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    kind TEXT NOT NULL,                 -- file | module | class | function | method | import
    parent_name TEXT DEFAULT '',
    language TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    signature TEXT DEFAULT '',
    docstring TEXT DEFAULT '',
    calls_json TEXT NOT NULL DEFAULT '[]',
    inherits_json TEXT NOT NULL DEFAULT '[]',
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_symbols_repo ON symbols(repo_id);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(repo_id, name);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    file_path TEXT NOT NULL,
    language TEXT NOT NULL,
    symbol_name TEXT DEFAULT '',
    class_name TEXT DEFAULT '',
    chunk_type TEXT NOT NULL,           -- function | class | method | module | window
    start_line INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    content TEXT NOT NULL,
    enriched_text TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_repo ON chunks(repo_id);

CREATE TABLE IF NOT EXISTS graph_nodes (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    node_type TEXT NOT NULL,            -- File | Module | Class | Function | Method | Import
    name TEXT NOT NULL,
    qualified_name TEXT NOT NULL,
    file_path TEXT DEFAULT '',
    language TEXT DEFAULT '',
    start_line INTEGER DEFAULT 0,
    end_line INTEGER DEFAULT 0,
    properties_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_gnodes_repo ON graph_nodes(repo_id);
CREATE INDEX IF NOT EXISTS idx_gnodes_name ON graph_nodes(repo_id, name);

CREATE TABLE IF NOT EXISTS graph_edges (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    rel_type TEXT NOT NULL,             -- CONTAINS | IMPORTS | CALLS | INHERITS | DEPENDS_ON
    weight REAL NOT NULL DEFAULT 1.0,
    properties_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_gedges_repo ON graph_edges(repo_id);
CREATE INDEX IF NOT EXISTS idx_gedges_src ON graph_edges(repo_id, source_id);
CREATE INDEX IF NOT EXISTS idx_gedges_tgt ON graph_edges(repo_id, target_id);

CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_conv_repo ON conversations(repo_id, session_id);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,                 -- user | assistant
    content TEXT NOT NULL,
    structured_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id);

CREATE TABLE IF NOT EXISTS investigations (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    kind TEXT NOT NULL,                 -- assistant | bug | impact
    query TEXT NOT NULL,
    summary TEXT DEFAULT '',
    result_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_inv_session ON investigations(session_id, created_at);

CREATE TABLE IF NOT EXISTS eval_runs (
    id TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    top_k INTEGER NOT NULL,
    use_reranking INTEGER NOT NULL,
    use_graph INTEGER NOT NULL,
    precision_at_k REAL NOT NULL,
    recall_at_k REAL NOT NULL,
    mrr REAL NOT NULL,
    context_relevance REAL,
    answer_relevance REAL,
    faithfulness REAL,
    ragas_used INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_eval_repo ON eval_runs(repo_id, created_at);

CREATE TABLE IF NOT EXISTS activity_logs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    repo_id TEXT,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_activity_session ON activity_logs(session_id, created_at);

CREATE TABLE IF NOT EXISTS runtime_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteDB:
    """Thread-safe SQLite helper with per-call connection checkout."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path or get_settings().sqlite_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_lock = threading.Lock()
        self._initialized = False
        self.init_schema()

    def init_schema(self) -> None:
        with self._init_lock:
            if self._initialized:
                return
            conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
            try:
                conn.executescript(SCHEMA_SQL)
                conn.commit()
            finally:
                conn.close()
            self._initialized = True

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def fetch_all(self, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def fetch_one(self, sql: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def execute(self, sql: str, params: tuple = ()) -> None:
        with self.connect() as conn:
            conn.execute(sql, params)

    def execute_many(self, sql: str, rows: List[tuple]) -> None:
        if not rows:
            return
        with self.connect() as conn:
            conn.executemany(sql, rows)

    def log_activity(
        self, session_id: str, action: str, detail: str, repo_id: Optional[str] = None
    ) -> None:
        import uuid

        self.execute(
            "INSERT INTO activity_logs (id, session_id, repo_id, action, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), session_id, repo_id, action, detail, utc_now()),
        )

    def get_runtime_setting(self, key: str, default: Any = None) -> Any:
        row = self.fetch_one("SELECT value_json FROM runtime_settings WHERE key = ?", (key,))
        if not row:
            return default
        try:
            return json.loads(row["value_json"])
        except Exception:
            return default

    def set_runtime_setting(self, key: str, value: Any) -> None:
        self.execute(
            "INSERT INTO runtime_settings (key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at",
            (key, json.dumps(value), utc_now()),
        )


_db_instance: Optional[SQLiteDB] = None


def get_db() -> SQLiteDB:
    global _db_instance
    if _db_instance is None:
        _db_instance = SQLiteDB()
    return _db_instance
