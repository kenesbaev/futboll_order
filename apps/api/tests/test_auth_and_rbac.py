from datetime import timedelta

import pyotp
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api import auth
from app.db import SessionLocal
from app.main import app
from app.models import Booking, CommissionLedger, TelegramLoginChallenge, User
from app.security import create_access_token, create_mfa_token, hash_token


def test_telegram_requires_own_uzbekistan_contact_and_one_time_code(seeded, monkeypatch):
    monkeypatch.setattr(auth, "random_code", lambda: "123456")
    client = TestClient(app)
    session = client.post("/api/v1/auth/telegram/session", json={"locale": "kaa"}).json()
    token = session["session_token"]
    start = {
        "message": {
            "chat": {"id": 777, "type": "private"},
            "from": {"id": 777},
            "text": f"/start {token}",
        }
    }
    assert client.post("/api/v1/auth/telegram/webhook", json=start).status_code == 200

    wrong_owner = {
        "message": {
            "chat": {"id": 777, "type": "private"},
            "from": {"id": 777},
            "contact": {"user_id": 999, "phone_number": "+998901234567"},
        }
    }
    client.post("/api/v1/auth/telegram/webhook", json=wrong_owner)
    invalid_phone = {
        "message": {
            "chat": {"id": 777, "type": "private"},
            "from": {"id": 777},
            "contact": {"user_id": 777, "phone_number": "+99890ABC1234"},
        }
    }
    client.post("/api/v1/auth/telegram/webhook", json=invalid_phone)
    with SessionLocal() as db:
        challenge = db.scalar(
            select(TelegramLoginChallenge).where(
                TelegramLoginChallenge.public_token_hash == hash_token(token)
            )
        )
        assert challenge.code_hash is None

    valid_contact = {
        "message": {
            "chat": {"id": 777, "type": "private"},
            "from": {"id": 777},
            "contact": {"user_id": 777, "phone_number": "+998901234567"},
        }
    }
    client.post("/api/v1/auth/telegram/webhook", json=valid_contact)
    verified = client.post(
        "/api/v1/auth/telegram/verify",
        json={"session_token": token, "code": "123456"},
    )
    assert verified.status_code == 200
    assert verified.json()["user"]["preferred_locale"] == "kaa"
    reused = client.post(
        "/api/v1/auth/telegram/verify",
        json={"session_token": token, "code": "123456"},
    )
    assert reused.status_code == 400


def test_telegram_code_attempt_limit(seeded, monkeypatch):
    monkeypatch.setattr(auth, "random_code", lambda: "123456")
    client = TestClient(app)
    session = client.post("/api/v1/auth/telegram/session", json={"locale": "ru"}).json()
    token = session["session_token"]
    client.post(
        "/api/v1/auth/telegram/webhook",
        json={
            "message": {
                "chat": {"id": 888, "type": "private"},
                "from": {"id": 888},
                "text": f"/start {token}",
            }
        },
    )
    client.post(
        "/api/v1/auth/telegram/webhook",
        json={
            "message": {
                "chat": {"id": 888, "type": "private"},
                "from": {"id": 888},
                "contact": {"user_id": 888, "phone_number": "+998909876543"},
            }
        },
    )
    for _ in range(5):
        response = client.post(
            "/api/v1/auth/telegram/verify",
            json={"session_token": token, "code": "000000"},
        )
        assert response.status_code == 400
    blocked = client.post(
        "/api/v1/auth/telegram/verify",
        json={"session_token": token, "code": "000000"},
    )
    assert blocked.status_code == 429


def test_admin_mfa_token_cannot_access_admin_api(seeded):
    client = TestClient(app)
    mfa_token = create_mfa_token(str(seeded["admin"]))
    blocked = client.get(
        "/api/v1/admin/dashboard", headers={"Authorization": f"Bearer {mfa_token}"}
    )
    assert blocked.status_code == 401
    code = pyotp.TOTP("JBSWY3DPEHPK3PXP").now()
    verified = client.post("/api/v1/auth/admin/mfa", json={"mfa_token": mfa_token, "code": code})
    assert verified.status_code == 200
    dashboard = client.get(
        "/api/v1/admin/dashboard",
        headers={"Authorization": f"Bearer {verified.json()['access_token']}"},
    )
    assert dashboard.status_code == 200


def test_owner_routes_are_role_and_ownership_scoped(seeded):
    client = TestClient(app)
    customer_token = create_access_token(str(seeded["customer"]), "customer")
    owner_token = create_access_token(str(seeded["owner"]), "owner")
    denied = client.get(
        "/api/v1/owner/venues", headers={"Authorization": f"Bearer {customer_token}"}
    )
    assert denied.status_code == 403
    venues = client.get("/api/v1/owner/venues", headers={"Authorization": f"Bearer {owner_token}"})
    assert venues.status_code == 200
    assert [item["slug"] for item in venues.json()] == ["test-arena"]


def test_owner_can_record_idempotent_paid_phone_booking(seeded):
    client = TestClient(app)
    owner_token = create_access_token(str(seeded["owner"]), "owner")
    headers = {"Authorization": f"Bearer {owner_token}"}
    payload = {
        "pitch_id": str(seeded["pitch"]),
        "client_name": "Phone Client",
        "phone": "+998907777777",
        "date": seeded["day"].isoformat(),
        "hours": [20],
        "idempotency_key": "phone-booking-key",
    }
    first = client.post("/api/v1/owner/bookings/manual", headers=headers, json=payload)
    second = client.post("/api/v1/owner/bookings/manual", headers=headers, json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json()["booking_id"] == second.json()["booking_id"]
    assert first.json()["source"] == "owner_phone"
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Booking)) == 1


def test_admin_payout_registry_is_idempotent(seeded):
    with SessionLocal() as db:
        admin = db.get(User, seeded["admin"])
        admin.admin_mfa_enabled = True
        db.add(
            CommissionLedger(
                owner_id=seeded["owner"],
                entry_type="adjustment",
                amount_uzs=100_000,
                balance_effect_uzs=100_000,
                details={"test": True},
            )
        )
        db.commit()
    client = TestClient(app)
    admin_token = create_access_token(str(seeded["admin"]), "admin")
    headers = {"Authorization": f"Bearer {admin_token}"}
    payload = {
        "owner_id": str(seeded["owner"]),
        "period_start": (seeded["day"] - timedelta(days=7)).isoformat(),
        "period_end": seeded["day"].isoformat(),
    }
    first = client.post("/api/v1/admin/payouts", headers=headers, json=payload)
    second = client.post("/api/v1/admin/payouts", headers=headers, json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    paid = client.post(
        f"/api/v1/admin/payouts/{first.json()['id']}/mark-paid",
        headers=headers,
        json={"reference": "BANK-TEST-001"},
    )
    repeated = client.post(
        f"/api/v1/admin/payouts/{first.json()['id']}/mark-paid",
        headers=headers,
        json={"reference": "BANK-TEST-001"},
    )
    assert paid.status_code == repeated.status_code == 200
    with SessionLocal() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(CommissionLedger)
                .where(CommissionLedger.entry_type == "payout")
            )
            == 1
        )
