import asyncio
from datetime import datetime, timedelta, timezone
import os
import secrets
from typing import Any

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from core.config import JWT_ALGORITHM, JWT_EXPIRE_DAYS, OTP_EXPIRE_MINUTES
from db.database import get_app_setting, set_app_setting
from db.users import get_user_by_id

_BEARER_SCHEME = HTTPBearer(auto_error=False)
_JWT_SECRET_CACHE: str | None = None


def get_jwt_secret() -> str:
    global _JWT_SECRET_CACHE
    env_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret
    if _JWT_SECRET_CACHE:
        return _JWT_SECRET_CACHE
    saved = get_app_setting("jwt_secret")
    if saved:
        _JWT_SECRET_CACHE = saved
        return saved
    generated = secrets.token_hex(32)
    set_app_setting("jwt_secret", generated)
    _JWT_SECRET_CACHE = generated
    return generated


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def generate_otp_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def otp_expiry_iso() -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=OTP_EXPIRE_MINUTES)).isoformat()


def create_access_token(user: dict[str, Any]) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["id"],
        "email": user["email"],
        "name": user["name"],
        "iat": now,
        "exp": now + timedelta(days=JWT_EXPIRE_DAYS),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER_SCHEME),
) -> dict[str, Any]:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    token = credentials.credentials
    try:
        payload = jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])
        user_id = str(payload.get("sub") or "")
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )

    user = await asyncio.to_thread(get_user_by_id, user_id)
    if not user or not user.get("is_verified"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found or not verified. Please sign in again.",
        )
    return {"id": user["id"], "name": user["name"], "email": user["email"]}
