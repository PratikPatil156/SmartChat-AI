import atexit
from contextlib import contextmanager
import sqlite3
import threading
from typing import Any, Iterator

from core.config import DB_PATH as DEFAULT_DB_PATH, get_database_url

DB_PATH = DEFAULT_DB_PATH

_PG_POOL: Any = None
_PG_POOL_URL: str = ""
_PG_LOCK = threading.Lock()


def get_db_path() -> str:
    return DB_PATH


def is_postgres() -> bool:
    return bool(get_database_url())


def _adapt_sql(sql: str) -> str:
    return sql.replace("?", "%s")


class _PgCursorAdapter:
    """Adapter exposing sqlite3-like `?` parameter substitution over a psycopg cursor."""

    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> "_PgCursorAdapter":
        self._cursor.execute(_adapt_sql(sql), params)
        return self

    def executemany(self, sql: str, seq_of_params: list[Any]) -> "_PgCursorAdapter":
        self._cursor.executemany(_adapt_sql(sql), seq_of_params)
        return self

    def fetchone(self) -> Any:
        return self._cursor.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cursor.fetchall()


class _PgConnectionAdapter:
    """Adapter wrapping a pooled psycopg connection with sqlite3-compatible cursor API."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def cursor(self) -> _PgCursorAdapter:
        return _PgCursorAdapter(self._conn.cursor())

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()


def _get_pg_pool() -> Any:
    global _PG_POOL, _PG_POOL_URL
    db_url = get_database_url()
    with _PG_LOCK:
        if _PG_POOL is not None and _PG_POOL_URL == db_url:
            return _PG_POOL
        if _PG_POOL is not None:
            try:
                _PG_POOL.close()
            except Exception:
                pass
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            conninfo=db_url,
            min_size=1,
            max_size=5,
            max_idle=180.0,
            kwargs={"prepare_threshold": 0},
            check=ConnectionPool.check_connection,
        )
        _PG_POOL = pool
        _PG_POOL_URL = db_url
        return _PG_POOL


def _close_pg_pool() -> None:
    global _PG_POOL
    if _PG_POOL is not None:
        try:
            _PG_POOL.close()
        except Exception:
            pass
        _PG_POOL = None


atexit.register(_close_pg_pool)


@contextmanager
def get_connection() -> Iterator[Any]:
    """Yield a SQLite or pooled PostgreSQL connection and guarantee clean release."""
    if is_postgres():
        pool = _get_pg_pool()
        with pool.connection() as pg_conn:
            try:
                yield _PgConnectionAdapter(pg_conn)
            except Exception:
                pg_conn.rollback()
                raise
    else:
        conn = sqlite3.connect(get_db_path(), check_same_thread=False)
        try:
            yield conn
        finally:
            conn.close()


def table_exists(cur: Any, table_name: str) -> bool:
    """Return True if a database table exists without aborting an active transaction."""
    if is_postgres():
        cur.execute("SELECT to_regclass(?)", (table_name,))
        row = cur.fetchone()
        return bool(row and row[0])
    cur.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    return bool(cur.fetchone())


def insert_ignore_thread_owner(cur: Any, thread_id: str, user_id: str) -> None:
    """Insert a thread ownership mapping without failing if already present."""
    if is_postgres():
        cur.execute(
            """
            INSERT INTO thread_owners (thread_id, user_id)
            VALUES (?, ?)
            ON CONFLICT (thread_id) DO NOTHING
            """,
            (str(thread_id), str(user_id)),
        )
    else:
        cur.execute(
            "INSERT OR IGNORE INTO thread_owners (thread_id, user_id) VALUES (?, ?)",
            (str(thread_id), str(user_id)),
        )


def init_ui_tables() -> None:
    """Initialize application UI, auth, and ownership tables and migrate schemas."""
    pg = is_postgres()
    id_col = "SERIAL PRIMARY KEY" if pg else "INTEGER PRIMARY KEY AUTOINCREMENT"

    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS thread_titles (
                thread_id TEXT PRIMARY KEY,
                title TEXT
            )
            """
        )
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS thread_images (
                id {id_col},
                thread_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                data_url TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS thread_pins (
                thread_id TEXT PRIMARY KEY,
                pinned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_verified INTEGER NOT NULL DEFAULT 0,
                otp_code TEXT,
                otp_expires_at TEXT,
                reset_otp_code TEXT,
                reset_otp_expires_at TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        if pg:
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_verified INTEGER NOT NULL DEFAULT 0")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_code TEXT")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS otp_expires_at TEXT")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_otp_code TEXT")
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS reset_otp_expires_at TEXT")
        else:
            cur.execute("PRAGMA table_info(users)")
            existing_user_cols = {row[1] for row in cur.fetchall()}
            if "is_verified" not in existing_user_cols:
                cur.execute("ALTER TABLE users ADD COLUMN is_verified INTEGER NOT NULL DEFAULT 0")
            if "otp_code" not in existing_user_cols:
                cur.execute("ALTER TABLE users ADD COLUMN otp_code TEXT")
            if "otp_expires_at" not in existing_user_cols:
                cur.execute("ALTER TABLE users ADD COLUMN otp_expires_at TEXT")
            if "reset_otp_code" not in existing_user_cols:
                cur.execute("ALTER TABLE users ADD COLUMN reset_otp_code TEXT")
            if "reset_otp_expires_at" not in existing_user_cols:
                cur.execute("ALTER TABLE users ADD COLUMN reset_otp_expires_at TEXT")

        # Remove any legacy demo account so only verified users can sign in
        cur.execute("SELECT id FROM users WHERE email=?", ("demo@smartchat.ai",))
        demo_row = cur.fetchone()
        if demo_row:
            cur.execute("DELETE FROM thread_owners WHERE user_id=?", (demo_row[0],))
            cur.execute("DELETE FROM users WHERE id=?", (demo_row[0],))

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS thread_owners (
                thread_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.commit()


def get_app_setting(key: str) -> str | None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT value FROM app_settings WHERE key=?", (key,))
        row = cur.fetchone()
        return str(row[0]) if row and row[0] else None


def set_app_setting(key: str, value: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO app_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (key, value),
        )
        conn.commit()
