from __future__ import annotations

import inspect
import os
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = PROJECT_ROOT / "data" / "quiz_history.db"


def _streamlit_secret(name: str, default: Optional[str] = None) -> Optional[str]:
    try:
        import streamlit as st  # type: ignore
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return default


def get_setting(name: str, default: Optional[str] = None) -> Optional[str]:
    value = os.environ.get(name)
    if value is not None and str(value).strip() != "":
        return str(value)
    return _streamlit_secret(name, default)


def get_database_mode() -> str:
    mode = (get_setting("APP_DATABASE_MODE", "sqlite") or "sqlite").strip().lower()
    if mode not in {"sqlite", "postgres"}:
        raise ValueError("APP_DATABASE_MODE doit valoir 'sqlite' ou 'postgres'.")
    return mode


def get_sqlite_path() -> Path:
    configured = get_setting("SQLITE_DB_PATH", "data/quiz_history.db") or "data/quiz_history.db"
    path = Path(configured)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def get_database_url() -> str:
    return get_setting("DATABASE_URL", "") or ""


def get_sqlite_connection() -> sqlite3.Connection:
    path = get_sqlite_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


@lru_cache(maxsize=1)
def _get_postgres_pool():
    database_url = get_database_url()
    if not database_url:
        raise RuntimeError("DATABASE_URL est vide. Renseigne la chaîne de connexion Supabase/PostgreSQL.")
    try:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
    except ImportError as exc:
        raise RuntimeError("psycopg_pool n'est pas installé. Lance : pip install -r requirements.txt") from exc

    started = time.perf_counter()
    pool = ConnectionPool(
        conninfo=database_url,
        min_size=1,
        max_size=5,
        kwargs={"row_factory": dict_row, "prepare_threshold": None},
        open=True,
    )
    pool.wait(timeout=30)
    print(f"[PERF][DB_POOL_INIT] {time.perf_counter() - started:.3f}s", flush=True)
    return pool


# Bound on the server for this request, independently of other Streamlit sessions.
_record_schema = ContextVar("learner_record_schema", default=None)


@contextmanager
def learner_records(*, trainer=False):
    schema = "formation_bilans" if trainer else "formation_stagiaires"
    token = _record_schema.set(schema)
    try:
        yield
    finally:
        _record_schema.reset(token)


@contextmanager
def get_postgres_connection(*, catalog=False):
    started = time.perf_counter()
    with _get_postgres_pool().connection(timeout=30) as conn:
        print(f"[PERF][DB_CHECKOUT] {time.perf_counter() - started:.3f}s", flush=True)
        schema = _record_schema.get()
        if catalog:
            # Shared quizzes and their schema live in public, even when a
            # learner or trainer has an active record namespace.
            conn.execute("SET LOCAL search_path TO public")
        elif schema:
            # Transaction-local settings also work with Supabase transaction pooling.
            # Resolve the learner table explicitly to fail closed on missing migrations.
            tables = ["learners", "quiz_attempts", "learner_answers", "session_participants", "session_answers"]
            match = conn.execute(
                "SELECT set_config('search_path', %s, true), has_schema_privilege(%s, 'USAGE') AND "
                "NOT EXISTS (SELECT 1 FROM unnest(%s::text[]) t WHERE to_regclass(t) IS NULL) AS ok",
                (schema + ",public", schema, [schema + "." + t for t in tables]),
            ).fetchone()
            if not match["ok"]:
                raise RuntimeError("Le stockage privé de la formation est indisponible.")
        yield conn


def get_connection(*, catalog=False):
    if get_database_mode() == "sqlite":
        return get_sqlite_connection()
    return get_postgres_connection(catalog=catalog)


def test_connection() -> Dict[str, Any]:
    mode = get_database_mode()
    if mode == "sqlite":
        path = get_sqlite_path()
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT sqlite_version() AS version").fetchone()
            tables = conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type='table'
                ORDER BY name
                """
            ).fetchall()
        return {
            "mode": "sqlite",
            "ok": True,
            "path": str(path),
            "version": row["version"] if row else "",
            "tables": [table["name"] for table in tables],
        }

    with get_postgres_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("select current_database() as database_name, version() as version")
            row = cur.fetchone()
            cur.execute(
                """
                select table_name
                from information_schema.tables
                where table_schema = 'public'
                order by table_name
                """
            )
            tables = cur.fetchall()
    return {
        "mode": "postgres",
        "ok": True,
        "database": row["database_name"] if row else "",
        "version": row["version"] if row else "",
        "tables": [table["table_name"] for table in tables],
    }
