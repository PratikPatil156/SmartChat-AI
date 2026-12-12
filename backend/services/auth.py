from datetime import datetime, timezone
from email.message import EmailMessage
import hmac
import json
import os
import smtplib
from typing import Any
import urllib.error
import urllib.request
import uuid

from fastapi import HTTPException, status

from ai.graph import retrieve_all_threads
from core.config import OTP_EXPIRE_MINUTES
from core.security import (
    create_access_token,
    generate_otp_code,
    hash_password,
    otp_expiry_iso,
    verify_password,
)
from db.users import (
    get_user_by_email,
    mark_user_verified_and_claim_legacy,
    save_pending_user,
    update_password_and_clear_reset_otp,
    update_reset_otp,
    update_user_otp,
)


def _post_json_email(provider: str, url: str, payload: dict[str, Any], headers: dict[str, str]) -> None:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "SmartChat-AI/1.0",
            **headers,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status >= 400:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"{provider} email service rejected the email.",
                )
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to send email via {provider} ({exc.code}): {err_body or exc.reason}",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to connect to {provider} email service: {exc}",
        )


def _send_via_resend(to_email: str, subject: str, text_body: str, html_body: str, api_key: str) -> None:
    from_email = os.getenv("RESEND_FROM_EMAIL", "").strip() or "SmartChat AI <onboarding@resend.dev>"
    _post_json_email(
        "Resend",
        "https://api.resend.com/emails",
        {
            "from": from_email,
            "to": [to_email],
            "subject": subject,
            "text": text_body,
            "html": html_body,
        },
        {"Authorization": f"Bearer {api_key}"},
    )


def _send_via_brevo(
    to_email: str,
    name: str,
    subject: str,
    html_body: str,
    api_key: str,
    sender_email: str,
) -> None:
    _post_json_email(
        "Brevo",
        "https://api.brevo.com/v3/smtp/email",
        {
            "sender": {"name": "SmartChat AI", "email": sender_email},
            "to": [{"name": name.strip() or to_email, "email": to_email}],
            "subject": subject,
            "htmlContent": f"<html><body>{html_body}</body></html>",
        },
        {"api-key": api_key},
    )


def _send_via_smtp(
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
    smtp_email: str,
    smtp_password: str,
) -> None:
    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    smtp_port = int(os.getenv("SMTP_PORT", "465").strip() or "465")
    clean_password = (
        smtp_password.replace(" ", "")
        if smtp_host == "smtp.gmail.com" and len(smtp_password.replace(" ", "")) == 16
        else smtp_password
    )
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"SmartChat AI <{smtp_email}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    try:
        if smtp_port == 465:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15) as server:
                server.login(smtp_email, clean_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(smtp_email, clean_password)
                server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="SMTP authentication failed. Check SMTP_EMAIL and Gmail App Password in .env.",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to send email via SMTP: {exc}",
        )


def _dispatch_email(to_email: str, name: str, subject: str, text_body: str, html_body: str) -> None:
    """Send an email using Brevo API, Resend API, or configured SMTP credentials."""
    brevo_api_key = os.getenv("BREVO_API_KEY", "").strip()
    brevo_sender = os.getenv("BREVO_SENDER_EMAIL", "").strip() or os.getenv("SMTP_EMAIL", "").strip()
    resend_api_key = os.getenv("RESEND_API_KEY", "").strip()
    smtp_email = os.getenv("SMTP_EMAIL", "").strip()
    smtp_password = os.getenv("SMTP_APP_PASSWORD", "").strip()

    if brevo_api_key and brevo_sender:
        _send_via_brevo(to_email, name, subject, html_body, brevo_api_key, brevo_sender)
        return

    if resend_api_key:
        _send_via_resend(to_email, subject, text_body, html_body, resend_api_key)
        return

    if smtp_email and smtp_password:
        _send_via_smtp(to_email, subject, text_body, html_body, smtp_email, smtp_password)
        return

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=(
            "Email OTP delivery is not configured yet. Add BREVO_API_KEY + BREVO_SENDER_EMAIL "
            "(recommended for Render Free Tier), RESEND_API_KEY, or SMTP_EMAIL + SMTP_APP_PASSWORD."
        ),
    )


def _build_otp_html(title: str, intro_line: str, otp_code: str) -> str:
    return f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;background:#ffffff;color:#0f172a;">
      <h2 style="margin:0 0 8px;font-size:20px;color:#0f172a;">{title}</h2>
      <p style="margin:0 0 18px;font-size:14px;color:#475569;line-height:1.5;">{intro_line}</p>
      <div style="font-size:32px;font-weight:700;letter-spacing:8px;text-align:center;padding:16px 20px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:12px;color:#4f46e5;margin-bottom:18px;">
        {otp_code}
      </div>
      <p style="margin:0;font-size:12px;color:#64748b;">
        This code expires in {OTP_EXPIRE_MINUTES} minutes. Never share it with anyone.
      </p>
    </div>
    """


def send_verification_email(to_email: str, name: str, otp_code: str) -> None:
    """Send a 6-digit account verification OTP email."""
    safe_name = name.strip() or "there"
    subject = f"{otp_code} is your SmartChat AI verification code"
    text_body = (
        f"Hi {safe_name},\n\n"
        f"Your 6-digit verification code for SmartChat AI is: {otp_code}\n\n"
        f"This code expires in {OTP_EXPIRE_MINUTES} minutes. If you did not create this account, you can ignore this email.\n"
    )
    html_body = _build_otp_html(
        "Verify your SmartChat AI email",
        f"Hi {safe_name}, enter this 6-digit code to activate your SmartChat AI account:",
        otp_code,
    )
    _dispatch_email(to_email, safe_name, subject, text_body, html_body)


def send_password_reset_email(to_email: str, name: str, otp_code: str) -> None:
    """Send a 6-digit password reset OTP email."""
    safe_name = name.strip() or "there"
    subject = f"{otp_code} is your SmartChat AI password reset code"
    text_body = (
        f"Hi {safe_name},\n\n"
        f"Your 6-digit password reset code for SmartChat AI is: {otp_code}\n\n"
        f"This code expires in {OTP_EXPIRE_MINUTES} minutes. If you did not request a password reset, you can safely ignore this email.\n"
    )
    html_body = _build_otp_html(
        "Reset your SmartChat AI password",
        f"Hi {safe_name}, enter this 6-digit code along with your new password:",
        otp_code,
    )
    _dispatch_email(to_email, safe_name, subject, text_body, html_body)


def _validate_otp_code(saved_otp: str | None, expires_at: str | None, input_otp: str) -> None:
    clean_otp = input_otp.strip()
    if len(clean_otp) != 6 or not clean_otp.isdigit():
        raise HTTPException(status_code=400, detail="Please enter the 6-digit numeric code.")
    if not saved_otp or not expires_at:
        raise HTTPException(status_code=400, detail="No active code found. Please request a new code.")

    try:
        expires_dt = datetime.fromisoformat(str(expires_at))
    except ValueError:
        raise HTTPException(status_code=400, detail="Code is invalid. Please request a new code.")

    if datetime.now(timezone.utc) > expires_dt:
        raise HTTPException(status_code=400, detail="Code expired. Please request a new code.")

    if not hmac.compare_digest(str(saved_otp), clean_otp):
        raise HTTPException(status_code=400, detail="Incorrect 6-digit code.")


def register_or_refresh_unverified_user(name: str, email: str, password: str) -> dict[str, Any]:
    clean_name = name.strip()
    clean_email = email.strip().lower()
    if len(clean_name) < 2:
        raise HTTPException(status_code=400, detail="Name must be at least 2 characters.")
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    existing = get_user_by_email(clean_email)
    if existing and existing["is_verified"]:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Please sign in.",
        )

    pw_hash = hash_password(password)
    otp_code = generate_otp_code()
    otp_expires_at = otp_expiry_iso()
    send_verification_email(clean_email, clean_name, otp_code)

    save_pending_user(
        existing_user_id=existing["id"] if existing else None,
        new_user_id=str(uuid.uuid4()),
        name=clean_name,
        email=clean_email,
        password_hash=pw_hash,
        otp_code=otp_code,
        otp_expires_at=otp_expires_at,
    )
    return {
        "requires_verification": True,
        "email": clean_email,
        "expires_in_minutes": OTP_EXPIRE_MINUTES,
        "message": f"6-digit verification code sent to {clean_email}.",
    }


def resend_user_otp(email: str) -> dict[str, Any]:
    clean_email = email.strip().lower()
    found = get_user_by_email(clean_email)
    if not found:
        raise HTTPException(status_code=404, detail="No account found for this email.")
    if found["is_verified"]:
        raise HTTPException(status_code=400, detail="This email is already verified. Please sign in.")

    otp_code = generate_otp_code()
    otp_expires_at = otp_expiry_iso()
    send_verification_email(found["email"], found["name"], otp_code)
    update_user_otp(found["id"], otp_code, otp_expires_at)
    return {
        "requires_verification": True,
        "email": found["email"],
        "expires_in_minutes": OTP_EXPIRE_MINUTES,
        "message": f"New 6-digit verification code sent to {found['email']}.",
    }


def verify_user_otp(email: str, otp: str) -> dict[str, Any]:
    clean_email = email.strip().lower()
    found = get_user_by_email(clean_email)
    if not found:
        raise HTTPException(status_code=404, detail="No account found for this email.")
    if found["is_verified"]:
        raise HTTPException(status_code=400, detail="Email is already verified. Please sign in.")

    _validate_otp_code(found["otp_code"], found["otp_expires_at"], otp)

    legacy_ids = [str(tid) for tid in retrieve_all_threads()]
    mark_user_verified_and_claim_legacy(found["id"], legacy_ids)
    user = {"id": found["id"], "name": found["name"], "email": found["email"]}
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": user}


def login_verified_user(email: str, password: str) -> dict[str, Any]:
    found = get_user_by_email(email)
    if not found or not verify_password(password, found["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not found["is_verified"]:
        resend_user_otp(found["email"])
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified yet. We sent a fresh 6-digit verification code to your email.",
        )
    user = {"id": found["id"], "name": found["name"], "email": found["email"]}
    token = create_access_token(user)
    return {"access_token": token, "token_type": "bearer", "user": user}


def request_password_reset(email: str) -> dict[str, Any]:
    clean_email = email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    found = get_user_by_email(clean_email)
    if not found:
        raise HTTPException(status_code=404, detail="No account found with this email address.")
    if not found["is_verified"]:
        raise HTTPException(
            status_code=400,
            detail="This email is not verified yet. Please sign in or create your account to verify it first.",
        )

    otp_code = generate_otp_code()
    otp_expires_at = otp_expiry_iso()
    send_password_reset_email(found["email"], found["name"], otp_code)
    update_reset_otp(found["id"], otp_code, otp_expires_at)
    return {
        "email": found["email"],
        "expires_in_minutes": OTP_EXPIRE_MINUTES,
        "message": f"6-digit password reset code sent to {found['email']}.",
    }


def reset_user_password(email: str, otp: str, new_password: str) -> dict[str, Any]:
    clean_email = email.strip().lower()
    if len(new_password) < 6:
        raise HTTPException(status_code=400, detail="New password must be at least 6 characters.")

    found = get_user_by_email(clean_email)
    if not found:
        raise HTTPException(status_code=404, detail="No account found with this email address.")
    if not found["is_verified"]:
        raise HTTPException(status_code=400, detail="Account is not verified yet.")

    _validate_otp_code(found["reset_otp_code"], found["reset_otp_expires_at"], otp)
    new_hash = hash_password(new_password)
    update_password_and_clear_reset_otp(found["id"], new_hash)
    return {
        "ok": True,
        "email": found["email"],
        "message": "Password reset successfully! Please sign in with your new password.",
    }
