import re
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pyotp
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.enums import UserRole
from app.models import OwnerAccess, TelegramLoginChallenge, User
from app.schemas import (
    AdminMfaVerify,
    DevLogin,
    OwnerGoogleLogin,
    TelegramSessionCreate,
    TelegramSessionRead,
    TelegramVerify,
    TokenRead,
    UserRead,
)
from app.security import (
    create_access_token,
    create_mfa_token,
    decode_access_token,
    hash_token,
    random_code,
    random_token,
    secure_equals,
    verify_google_credential,
)

router = APIRouter(prefix="/auth", tags=["auth"])
settings = get_settings()


async def _telegram_send(chat_id: int, text: str, reply_markup: dict | None = None) -> None:
    if not settings.telegram_bot_token:
        return
    payload: dict = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json=payload,
        )
        response.raise_for_status()


@router.post("/telegram/session", response_model=TelegramSessionRead)
def create_telegram_session(
    payload: TelegramSessionCreate,
    db: Session = Depends(get_db),
) -> TelegramSessionRead:
    token = random_token(24)
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    db.add(
        TelegramLoginChallenge(
            public_token_hash=hash_token(token),
            locale=payload.locale,
            expires_at=expires_at,
        )
    )
    db.commit()
    return TelegramSessionRead(
        session_token=token,
        bot_url=f"https://t.me/{settings.telegram_bot_username}?start={token}",
        expires_at=expires_at,
    )


@router.post("/telegram/webhook", include_in_schema=False)
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if settings.telegram_webhook_secret and not secure_equals(
        x_telegram_bot_api_secret_token or "", settings.telegram_webhook_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid Telegram webhook secret")
    update = await request.json()
    message = update.get("message") or {}
    chat = message.get("chat") or {}
    sender = message.get("from") or {}
    if chat.get("type") != "private" or not sender.get("id"):
        return {"ok": True}

    chat_id = int(chat["id"])
    text_value = str(message.get("text") or "")
    if text_value.startswith("/start"):
        parts = text_value.split(maxsplit=1)
        if len(parts) != 2:
            await _telegram_send(
                chat_id, "StadionGo saytında kirishti baslań / Откройте вход на сайте StadionGo"
            )
            return {"ok": True}
        challenge = db.scalar(
            select(TelegramLoginChallenge).where(
                TelegramLoginChallenge.public_token_hash == hash_token(parts[1]),
                TelegramLoginChallenge.expires_at > datetime.now(UTC),
                TelegramLoginChallenge.used_at.is_(None),
            )
        )
        if not challenge:
            await _telegram_send(chat_id, "Silteme eskirgen / Ссылка истекла")
            return {"ok": True}
        challenge.telegram_id = chat_id
        db.commit()
        await _telegram_send(
            chat_id,
            "Tildi tańlań / Выберите язык",
            {
                "keyboard": [[{"text": "Qaraqalpaqsha"}, {"text": "Русский"}]],
                "resize_keyboard": True,
            },
        )
        return {"ok": True}

    challenge = db.scalar(
        select(TelegramLoginChallenge)
        .where(
            TelegramLoginChallenge.telegram_id == chat_id,
            TelegramLoginChallenge.expires_at > datetime.now(UTC),
            TelegramLoginChallenge.used_at.is_(None),
        )
        .order_by(TelegramLoginChallenge.expires_at.desc())
    )
    if not challenge:
        return {"ok": True}
    if text_value in {"Qaraqalpaqsha", "Русский"}:
        challenge.locale = "kaa" if text_value == "Qaraqalpaqsha" else "ru"
        db.commit()
        prompt = (
            "Telefon nomerińizdi jiberiń"
            if challenge.locale == "kaa"
            else "Отправьте свой номер телефона"
        )
        await _telegram_send(
            chat_id,
            prompt,
            {
                "keyboard": [[{"text": prompt, "request_contact": True}]],
                "resize_keyboard": True,
                "one_time_keyboard": True,
            },
        )
        return {"ok": True}

    contact = message.get("contact") or {}
    if contact:
        if int(contact.get("user_id") or 0) != int(sender["id"]):
            await _telegram_send(chat_id, "Tek óz nomerińiz / Отправьте только собственный номер")
            return {"ok": True}
        phone = "+" + str(contact.get("phone_number") or "").lstrip("+")
        if not re.fullmatch(r"\+998\d{9}", phone):
            await _telegram_send(chat_id, "Tek +998 nomeri / Нужен номер +998")
            return {"ok": True}
        code = random_code()
        challenge.phone = phone
        challenge.code_hash = hash_token(code)
        db.commit()
        await _telegram_send(
            chat_id, f"StadionGo kodi / Код StadionGo: {code}", {"remove_keyboard": True}
        )
    return {"ok": True}


@router.post("/telegram/verify", response_model=TokenRead)
def verify_telegram_code(payload: TelegramVerify, db: Session = Depends(get_db)) -> TokenRead:
    challenge = db.scalar(
        select(TelegramLoginChallenge).where(
            TelegramLoginChallenge.public_token_hash == hash_token(payload.session_token)
        )
    )
    now = datetime.now(UTC)
    if not challenge or challenge.used_at or challenge.expires_at <= now:
        raise HTTPException(status_code=400, detail="Challenge expired")
    challenge.attempts += 1
    if challenge.attempts > 5:
        db.commit()
        raise HTTPException(status_code=429, detail="Too many attempts")
    if not challenge.code_hash or not secure_equals(challenge.code_hash, hash_token(payload.code)):
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid code")
    user = db.scalar(
        select(User).where(
            or_(User.telegram_id == challenge.telegram_id, User.phone == challenge.phone)
        )
    )
    if not user:
        user = User(
            role=UserRole.CUSTOMER.value,
            display_name=f"Telegram {challenge.telegram_id}",
            phone=challenge.phone,
            telegram_id=challenge.telegram_id,
            phone_verified_at=now,
            preferred_locale=challenge.locale,
        )
        db.add(user)
    else:
        user.telegram_id = challenge.telegram_id
        user.phone = challenge.phone
        user.phone_verified_at = now
        user.preferred_locale = challenge.locale
    challenge.used_at = now
    db.commit()
    db.refresh(user)
    return TokenRead(
        access_token=create_access_token(str(user.id), user.role),
        user=UserRead.model_validate(user),
    )


@router.post("/google/owner")
def owner_google_login(payload: OwnerGoogleLogin, db: Session = Depends(get_db)) -> dict:
    google = verify_google_credential(payload.credential)
    google_sub = str(google["sub"])
    email = str(google["email"]).lower()
    user = db.scalar(select(User).where(User.google_sub == google_sub))
    if user and user.role == UserRole.ADMIN.value:
        return {"mfa_required": True, "mfa_token": create_mfa_token(str(user.id))}

    admin = db.scalar(
        select(User).where(
            User.email == email,
            User.role == UserRole.ADMIN.value,
            User.is_active.is_(True),
        )
    )
    if admin:
        if admin.google_sub and admin.google_sub != google_sub:
            raise HTTPException(status_code=403, detail="Admin identity mismatch")
        if not admin.admin_totp_secret:
            raise HTTPException(status_code=403, detail="Admin MFA is not configured")
        admin.google_sub = google_sub
        db.commit()
        return {"mfa_required": True, "mfa_token": create_mfa_token(str(admin.id))}

    access = db.scalar(
        select(OwnerAccess).where(OwnerAccess.email == email, OwnerAccess.is_active.is_(True))
    )
    if not access:
        raise HTTPException(status_code=403, detail="Owner email is not authorised")
    if access.owner_user_id:
        user = db.get(User, access.owner_user_id)
        if not user or (user.google_sub and user.google_sub != google_sub):
            raise HTTPException(status_code=403, detail="Owner identity mismatch")
    else:
        user = User(
            role=UserRole.OWNER.value,
            google_sub=google_sub,
            email=email,
            display_name=str(google.get("name") or email),
            avatar_url=google.get("picture"),
            preferred_locale="kaa",
        )
        db.add(user)
        db.flush()
        access.owner_user_id = user.id
    if not user.google_sub:
        user.google_sub = google_sub
    db.commit()
    db.refresh(user)
    return TokenRead(
        access_token=create_access_token(str(user.id), user.role),
        user=UserRead.model_validate(user),
    )


@router.post("/admin/mfa", response_model=TokenRead)
def verify_admin_mfa(payload: AdminMfaVerify, db: Session = Depends(get_db)) -> TokenRead:
    claims = decode_access_token(payload.mfa_token)
    if claims.get("scope") != "admin_mfa":
        raise HTTPException(status_code=401, detail="Invalid MFA token")
    user = db.get(User, uuid.UUID(claims["sub"]))
    if not user or user.role != UserRole.ADMIN.value or not user.admin_totp_secret:
        raise HTTPException(status_code=403, detail="Admin MFA is not configured")
    if not pyotp.TOTP(user.admin_totp_secret).verify(payload.code, valid_window=1):
        raise HTTPException(status_code=401, detail="Invalid MFA code")
    user.admin_mfa_enabled = True
    db.commit()
    return TokenRead(
        access_token=create_access_token(str(user.id), user.role),
        user=UserRead.model_validate(user),
    )


@router.post("/dev-login", response_model=TokenRead)
def dev_login(payload: DevLogin, db: Session = Depends(get_db)) -> TokenRead:
    if settings.is_production:
        raise HTTPException(status_code=404, detail="Not found")
    email = f"demo-{payload.role}@stadiongo.local"
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        raise HTTPException(status_code=404, detail="Run the seed command first")
    return TokenRead(
        access_token=create_access_token(str(user.id), user.role),
        user=UserRead.model_validate(user),
    )
