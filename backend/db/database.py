from contextlib import contextmanager
import sqlite3
from typing import Iterator

from core.config import DB_PATH as DEFAULT_DB_PATH

DB_PATH = DEFAULT_DB_PATH


def get_db_path() -> str:
    return DB_PATH


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection and guarantee it is closed on exit."""
    conn = sqlite3.connect(get_db_path(), check_same_thread=False)
    try:
        yield conn
    finally:
        conn.close()


def init_ui_tables() -> None:
    """Initialize application UI, auth, and ownership tables and migrate schemas."""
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
            """
            CREATE TABLE IF NOT EXISTS thread_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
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
