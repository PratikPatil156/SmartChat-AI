from fastapi import HTTPException

from db.database import get_connection, insert_ignore_thread_owner, is_postgres, table_exists
from rag_utils import delete_thread_documents


def assign_thread_owner(thread_id: str, user_id: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        insert_ignore_thread_owner(cur, thread_id, user_id)
        conn.commit()


def get_user_owned_thread_ids(user_id: str) -> set[str]:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT thread_id FROM thread_owners WHERE user_id=?",
            (str(user_id),),
        )
        return {str(row[0]) for row in cur.fetchall()}


def assert_thread_access(thread_id: str, user_id: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT user_id FROM thread_owners WHERE thread_id=?",
            (str(thread_id),),
        )
        row = cur.fetchone()
        if row:
            if str(row[0]) != str(user_id):
                raise HTTPException(status_code=403, detail="You do not have access to this conversation.")
            return
        # Unowned thread: only allow claiming if no checkpoints already exist for another session
        if table_exists(cur, "checkpoints"):
            cur.execute("SELECT 1 FROM checkpoints WHERE thread_id=? LIMIT 1", (str(thread_id),))
            if cur.fetchone():
                raise HTTPException(status_code=403, detail="You do not have access to this conversation.")
        cur.execute(
            "INSERT INTO thread_owners (thread_id, user_id) VALUES (?, ?)",
            (str(thread_id), str(user_id)),
        )
        conn.commit()


def get_saved_thread_title(thread_id: str) -> str | None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT title FROM thread_titles WHERE thread_id=?", (str(thread_id),))
        row = cur.fetchone()
        return row[0] if row else None


def save_thread_title(thread_id: str, title: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO thread_titles (thread_id, title)
            VALUES (?, ?)
            ON CONFLICT(thread_id) DO UPDATE SET title=excluded.title
            """,
            (str(thread_id), title),
        )
        conn.commit()


def save_thread_image(thread_id: str, filename: str, data_url: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO thread_images (thread_id, filename, data_url) VALUES (?, ?, ?)",
            (str(thread_id), filename, data_url),
        )
        conn.commit()


def get_thread_image_map(thread_id: str) -> dict[str, str]:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT filename, data_url FROM thread_images WHERE thread_id=? ORDER BY id ASC",
            (str(thread_id),),
        )
        return {row[0]: row[1] for row in cur.fetchall()}


def get_pinned_thread_ids() -> set[str]:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT thread_id FROM thread_pins")
        return {str(row[0]) for row in cur.fetchall()}


def set_thread_pinned(thread_id: str, pinned: bool) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        if pinned:
            cur.execute(
                """
                INSERT INTO thread_pins (thread_id, pinned_at)
                VALUES (?, CURRENT_TIMESTAMP)
                ON CONFLICT(thread_id) DO UPDATE SET pinned_at=CURRENT_TIMESTAMP
                """,
                (str(thread_id),),
            )
        else:
            cur.execute("DELETE FROM thread_pins WHERE thread_id=?", (str(thread_id),))
        conn.commit()


def delete_thread_all(thread_id: str) -> None:
    ckpt_tables = (
        ("checkpoint_writes", "checkpoint_blobs", "checkpoints")
        if is_postgres()
        else ("writes", "checkpoints")
    )
    with get_connection() as conn:
        cur = conn.cursor()
        for tbl in ckpt_tables:
            if table_exists(cur, tbl):
                cur.execute(f"DELETE FROM {tbl} WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_titles WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_images WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_pins WHERE thread_id=?", (str(thread_id),))
        cur.execute("DELETE FROM thread_owners WHERE thread_id=?", (str(thread_id),))
        conn.commit()
    delete_thread_documents(thread_id)
