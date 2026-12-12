from typing import Any

from db.database import get_connection


def get_user_by_email(email: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, name, email, password_hash, is_verified, otp_code, otp_expires_at,
                   reset_otp_code, reset_otp_expires_at
            FROM users WHERE email=?
            """,
            (email.strip().lower(),),
        )
        row = cur.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "name": row[1],
            "email": row[2],
            "password_hash": row[3],
            "is_verified": bool(row[4]),
            "otp_code": row[5],
            "otp_expires_at": row[6],
            "reset_otp_code": row[7],
            "reset_otp_expires_at": row[8],
        }


def get_user_by_id(user_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT id, name, email, is_verified FROM users WHERE id=?",
            (str(user_id),),
        )
        row = cur.fetchone()
        if not row:
            return None
        return {"id": row[0], "name": row[1], "email": row[2], "is_verified": bool(row[3])}


def save_pending_user(
    existing_user_id: str | None,
    new_user_id: str,
    name: str,
    email: str,
    password_hash: str,
    otp_code: str,
    otp_expires_at: str,
) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        if existing_user_id:
            cur.execute(
                """
                UPDATE users
                SET name=?, password_hash=?, otp_code=?, otp_expires_at=?
                WHERE id=?
                """,
                (name, password_hash, otp_code, otp_expires_at, existing_user_id),
            )
        else:
            cur.execute(
                """
                INSERT INTO users (id, name, email, password_hash, is_verified, otp_code, otp_expires_at)
                VALUES (?, ?, ?, ?, 0, ?, ?)
                """,
                (new_user_id, name, email, password_hash, otp_code, otp_expires_at),
            )
        conn.commit()


def update_user_otp(user_id: str, otp_code: str, otp_expires_at: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET otp_code=?, otp_expires_at=? WHERE id=?",
            (otp_code, otp_expires_at, user_id),
        )
        conn.commit()


def update_reset_otp(user_id: str, reset_otp_code: str, reset_otp_expires_at: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET reset_otp_code=?, reset_otp_expires_at=? WHERE id=?",
            (reset_otp_code, reset_otp_expires_at, user_id),
        )
        conn.commit()


def update_password_and_clear_reset_otp(user_id: str, password_hash: str) -> None:
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET password_hash=?, reset_otp_code=NULL, reset_otp_expires_at=NULL WHERE id=?",
            (password_hash, user_id),
        )
        conn.commit()


def mark_user_verified_and_claim_legacy(user_id: str, legacy_thread_ids: list[str]) -> None:
    """Activate user, clear OTP fields, and assign legacy threads if first verified account."""
    with get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users WHERE is_verified = 1 AND id != ?", (user_id,))
        is_first_verified_user = cur.fetchone()[0] == 0

        cur.execute(
            "UPDATE users SET is_verified=1, otp_code=NULL, otp_expires_at=NULL WHERE id=?",
            (user_id,),
        )
        if is_first_verified_user:
            for tid in legacy_thread_ids:
                cur.execute(
                    "INSERT OR IGNORE INTO thread_owners (thread_id, user_id) VALUES (?, ?)",
                    (str(tid), user_id),
                )
        conn.commit()
