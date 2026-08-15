import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.config import get_settings

settings = get_settings()


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def random_token(bytes_count: int = 32) -> str:
    return secrets.token_urlsafe(bytes_count)


def random_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def create_access_token(user_id: str, role: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": user_id,
            "role": role,
            "iat": now,
            "exp": now + timedelta(minutes=settings.jwt_minutes),
        },
        settings.app_secret,
        algorithm="HS256",
    )


def create_mfa_token(user_id: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": user_id,
            "scope": "admin_mfa",
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        settings.app_secret,
        algorithm="HS256",
    )


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.app_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        ) from exc


def verify_google_credential(credential: str) -> dict:
    if not settings.google_client_id:
        raise HTTPException(status_code=503, detail="Google authentication is not configured")
    try:
        payload = id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            settings.google_client_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid Google credential") from exc
    if not payload.get("sub") or not payload.get("email_verified"):
        raise HTTPException(status_code=401, detail="Google account is not verified")
    return payload


def secure_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode(), right.encode())
