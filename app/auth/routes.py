import hashlib
import hmac
import json
import logging
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import quote
from fastapi import APIRouter, HTTPException, status, Header, Depends, Request, BackgroundTasks, Query
from fastapi.responses import PlainTextResponse
from pymongo import ReturnDocument
from app.database import get_database
from app.auth.models import SendOTPRequest, VerifyOTPRequest
from app.auth.otp_service import create_and_store_otp, verify_otp_code, normalize_phone
from app.auth.auth_service import get_or_create_user, create_dev_session, get_user_by_session, delete_session
from app.services.whatsapp_service import whatsapp_service
from app.auth.rate_limiter import rate_limiter, get_client_ip

logger = logging.getLogger("auth_routes")
router = APIRouter(tags=["Authentication"])

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_LOGIN_CODE_PATTERN = re.compile(r"\b(BK3D-[A-Z0-9]{6})\b", re.IGNORECASE)
_WA_SESSION_TTL_SECONDS = 300


def _generate_login_code() -> str:
    return "BK3D-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))


def _verify_meta_signature(raw_body: bytes, signature_header: Optional[str]) -> bool:
    app_secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    if not app_secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())

def extract_token(authorization: Optional[str] = Header(None), x_auth_token: Optional[str] = Header(None)) -> Optional[str]:
    """Helper to extract dev session token from Authorization or x-auth-token header."""
    if authorization and authorization.startswith("Bearer "):
        return authorization.split("Bearer ")[1].strip()
    if x_auth_token:
        return x_auth_token.strip()
    return None

@router.post("/send-otp")
@router.post("/auth/send-otp")
@router.post("/api/auth/send-otp")
async def send_otp(payload: SendOTPRequest, request: Request):
    """
    1. Validates phone number.
    2. Enforces 3 requests/minute rate limit.
    3. Generates 6-digit OTP and dispatches via Meta WhatsApp API.
    """
    if not payload.phone or len(payload.phone.strip()) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a valid mobile phone number."
        )

    clean_phone = normalize_phone(payload.phone)
    client_ip = get_client_ip(request)

    # Rate limiting: Max 3 OTP requests per 2 minutes (120s)
    rate_limiter.check_rate_limit(
        identifier=f"send_otp:{client_ip}:{clean_phone}",
        max_requests=3,
        window_seconds=120,
        custom_message="Too many OTP requests for this number. Please wait 2 minutes (120 seconds) before requesting another OTP."
    )

    raw_otp, otp_doc = await create_and_store_otp(clean_phone)
    is_prod = os.getenv("ENVIRONMENT", "production").lower() == "production"
    otp_dev_env = os.getenv("OTP_DEV_MODE", "").strip().lower()
    use_dev_otp = (
        otp_dev_env in ("true", "1", "yes")
        or (otp_dev_env != "false" and (not is_prod or not whatsapp_service.access_token))
    )

    if use_dev_otp:
        # Dev OTP mode active (or Meta WhatsApp API not configured yet): return OTP for on-screen verification
        if whatsapp_service.access_token and not is_prod:
            await whatsapp_service.send_otp_message(clean_phone, raw_otp)
        print(f"\n[OTP DEV MODE] Login OTP for +{clean_phone}: {raw_otp}\n")
        return {
            "success": True,
            "message": "Dev mode active: OTP generated for login.",
            "phone": clean_phone,
            "dev_mode": True,
            "dev_otp": raw_otp,
        }

    # Production WhatsApp mode (OTP_DEV_MODE=false and/or token configured): deliver OTP via Meta WhatsApp Cloud API
    wa_res = await whatsapp_service.send_otp_message(clean_phone, raw_otp)

    if not wa_res.get("sent"):
        err_msg = wa_res.get("reason") or "Failed to deliver WhatsApp verification code. Please check your phone number."
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=err_msg
        )

    return {
        "success": True,
        "message": "Verification code sent to your WhatsApp.",
        "phone": clean_phone
    }

@router.post("/verify-otp")
@router.post("/auth/verify-otp")
@router.post("/api/auth/verify-otp")
async def verify_otp(payload: VerifyOTPRequest, request: Request, background_tasks: BackgroundTasks):
    """
    1. Enforces 5 attempts per 2 minutes rate limit.
    2. Verifies 6-digit OTP against stored hash (2 min expiry).
    3. Auto-creates user if non-existent & returns session token.
    """
    if not payload.phone or not payload.otp:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Phone number and 6-digit OTP are required."
        )

    clean_phone = normalize_phone(payload.phone)
    client_ip = get_client_ip(request)

    # Rate limiting: Max 5 attempts per 2 minutes (120s)
    rate_limiter.check_rate_limit(
        identifier=f"verify_otp:{client_ip}:{clean_phone}",
        max_requests=5,
        window_seconds=120,
        custom_message="Too many OTP verification attempts. Please wait 2 minutes (120 seconds) before trying again."
    )

    valid, msg = await verify_otp_code(clean_phone, payload.otp)
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=msg
        )

    # Auto-create or fetch user
    user = await get_or_create_user(clean_phone)
    
    # Establish dev session
    token = await create_dev_session(user["_id"])

    return {
        "success": True,
        "message": "OTP verified successfully.",
        "token": token,
        "user": {
            "id": user["_id"],
            "phone": user["phone"],
            "name": user.get("name", "Guest"),
            "email": user.get("email")
        }
    }

@router.get("/me")
@router.get("/auth/me")
@router.get("/api/auth/me")
async def get_me(token: Optional[str] = Depends(extract_token)):
    """
    Exposes development authentication status.
    Returns authenticated state and current user info.
    """
    if not token:
        return {"authenticated": False, "user": None}

    user = await get_user_by_session(token)
    if not user:
        return {"authenticated": False, "user": None}

    return {
        "authenticated": True,
        "user": {
            "id": user["_id"],
            "phone": user["phone"],
            "name": user.get("name"),
            "email": user.get("email")
        }
    }

@router.post("/logout")
@router.post("/auth/logout")
@router.post("/api/auth/logout")
async def logout(token: Optional[str] = Depends(extract_token)):
    """Clears development authentication state."""
    if token:
        await delete_session(token)
    return {
        "success": True,
        "message": "Logged out successfully."
    }


@router.post("/whatsapp-login/start")
@router.post("/auth/whatsapp-login/start")
@router.post("/api/auth/whatsapp-login/start")
async def start_whatsapp_login(request: Request):
    """Creates a short-lived 1-Tap user-initiated WhatsApp login session (no Meta template required)."""
    client_ip = get_client_ip(request)
    rate_limiter.check_rate_limit(
        identifier=f"wa_login_start:{client_ip}",
        max_requests=20,
        window_seconds=60,
        custom_message="Too many login attempts. Please wait a minute and try again."
    )

    db = get_database()
    now = datetime.utcnow()
    expires_at = now + timedelta(seconds=_WA_SESSION_TTL_SECONDS)
    session_id = secrets.token_urlsafe(24)
    code = _generate_login_code()

    await db.wa_login_sessions.insert_one({
        "session_id": session_id,
        "code": code,
        "status": "pending",
        "created_at": now,
        "expires_at": expires_at,
        "ip": client_ip,
    })

    business_number = whatsapp_service.business_number
    prefill = f"Verify BanaoKuch3D Login Code: {code}"
    wa_url = f"https://wa.me/{business_number}?text={quote(prefill)}"

    return {
        "success": True,
        "session_id": session_id,
        "code": code,
        "wa_url": wa_url,
        "business_number": business_number,
        "expires_in": _WA_SESSION_TTL_SECONDS,
    }


@router.get("/whatsapp-login/status")
@router.get("/auth/whatsapp-login/status")
@router.get("/api/auth/whatsapp-login/status")
async def get_whatsapp_login_status(session_id: str = Query(..., min_length=8)):
    """Polls whether the user's WhatsApp message has been verified via webhook."""
    db = get_database()
    now = datetime.utcnow()
    doc = await db.wa_login_sessions.find_one({"session_id": session_id})

    if not doc:
        return {"status": "invalid"}

    if doc.get("status") == "consumed":
        return {"status": "consumed"}

    if doc.get("expires_at") and doc["expires_at"] < now:
        await db.wa_login_sessions.update_one(
            {"_id": doc["_id"], "status": "pending"},
            {"$set": {"status": "expired"}}
        )
        return {"status": "expired"}

    if doc.get("status") != "verified":
        return {"status": "pending"}

    claimed = await db.wa_login_sessions.find_one_and_update(
        {"_id": doc["_id"], "status": "verified"},
        {"$set": {"status": "consumed", "consumed_at": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not claimed:
        return {"status": "consumed"}

    phone = claimed.get("phone")
    if not phone:
        return {"status": "invalid"}

    user = await get_or_create_user(phone)
    wa_name = (claimed.get("wa_profile_name") or "").strip()
    if wa_name and (user.get("name") in (None, "", "Guest")):
        await db.users.update_one(
            {"_id": user["_id"]} if not isinstance(user["_id"], str) else {"phone": user["phone"]},
            {"$set": {"name": wa_name}}
        )
        user["name"] = wa_name

    session_token = await create_dev_session(user["_id"])
    return {
        "status": "verified",
        "token": session_token,
        "user": {
            "id": user["_id"],
            "phone": user["phone"],
            "name": user.get("name"),
            "email": user.get("email"),
        },
    }


@router.get("/whatsapp/webhook")
@router.get("/api/whatsapp/webhook")
async def verify_whatsapp_webhook(
    hub_mode: Optional[str] = Query(None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(None, alias="hub.challenge"),
):
    """Meta WhatsApp Cloud API Webhook verification handshake."""
    expected_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
    if (
        hub_mode == "subscribe"
        and expected_token
        and hub_verify_token
        and hmac.compare_digest(hub_verify_token.strip(), expected_token)
    ):
        return PlainTextResponse(content=hub_challenge or "", status_code=200)

    logger.warning(f"Meta webhook verification failed (mode={hub_mode!r}, token_present={bool(hub_verify_token)}, env_present={bool(expected_token)})")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification failed")


@router.post("/whatsapp/webhook")
@router.post("/api/whatsapp/webhook")
async def receive_whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: Optional[str] = Header(None),
):
    """Receives inbound WhatsApp messages from Meta webhook to complete 1-Tap logins."""
    raw_body = await request.body()
    if not _verify_meta_signature(raw_body, x_hub_signature_256):
        logger.warning("Rejected WhatsApp webhook due to invalid X-Hub-Signature-256")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        return {"status": "ignored"}

    db = get_database()
    now = datetime.utcnow()

    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value") or {}
            contacts_by_id = {}
            for c in value.get("contacts", []) or []:
                wa_id = c.get("wa_id")
                profile_name = (c.get("profile") or {}).get("name")
                if wa_id and profile_name:
                    contacts_by_id[str(wa_id)] = str(profile_name).strip()

            for msg in value.get("messages", []) or []:
                raw_from = msg.get("from")
                if not raw_from:
                    continue
                text_body = (
                    (msg.get("text") or {}).get("body")
                    or (msg.get("button") or {}).get("text")
                    or ((msg.get("interactive") or {}).get("button_reply") or {}).get("title")
                    or ""
                )
                match = _LOGIN_CODE_PATTERN.search(text_body)
                if not match:
                    continue

                code = match.group(1).upper()
                clean_phone = normalize_phone(str(raw_from))
                profile_name = contacts_by_id.get(str(raw_from)) or ""

                updated = await db.wa_login_sessions.find_one_and_update(
                    {
                        "code": code,
                        "status": "pending",
                        "expires_at": {"$gte": now},
                    },
                    {
                        "$set": {
                            "status": "verified",
                            "phone": clean_phone,
                            "wa_profile_name": profile_name,
                            "verified_at": now,
                        }
                    },
                    return_document=ReturnDocument.AFTER,
                )

                if updated:
                    logger.info(f"1-Tap WhatsApp login verified for {clean_phone} (code={code})")
                    background_tasks.add_task(
                        whatsapp_service.send_text_message,
                        clean_phone,
                        "Verified! You're now logged in to BanaoKuch3D.",
                    )

    return {"status": "ok"}
