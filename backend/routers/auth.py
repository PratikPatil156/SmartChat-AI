import asyncio
from typing import Any

from fastapi import APIRouter, Depends

from core.security import get_current_user
from schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResendOtpRequest,
    ResetPasswordRequest,
    VerifyOtpRequest,
)
from services.auth import (
    login_verified_user,
    register_or_refresh_unverified_user,
    request_password_reset,
    resend_user_otp,
    reset_user_password,
    verify_user_otp,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register")
async def register_user(payload: RegisterRequest) -> dict[str, Any]:
    return await asyncio.to_thread(
        register_or_refresh_unverified_user,
        payload.name,
        payload.email,
        payload.password,
    )


@router.post("/verify-otp")
async def verify_otp(payload: VerifyOtpRequest) -> dict[str, Any]:
    return await asyncio.to_thread(verify_user_otp, payload.email, payload.otp)


@router.post("/resend-otp")
async def resend_otp(payload: ResendOtpRequest) -> dict[str, Any]:
    return await asyncio.to_thread(resend_user_otp, payload.email)


@router.post("/login")
async def login_user(payload: LoginRequest) -> dict[str, Any]:
    return await asyncio.to_thread(login_verified_user, payload.email, payload.password)


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest) -> dict[str, Any]:
    return await asyncio.to_thread(request_password_reset, payload.email)


@router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest) -> dict[str, Any]:
    return await asyncio.to_thread(
        reset_user_password,
        payload.email,
        payload.otp,
        payload.new_password,
    )


@router.get("/me")
async def get_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {"user": user}
