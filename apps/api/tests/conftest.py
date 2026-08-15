import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

os.environ["DATABASE_URL"] = (
    "postgresql+psycopg://stadiongo:stadiongo@127.0.0.1:55432/stadiongo_test"
)
os.environ["APP_ENV"] = "test"
os.environ["APP_SECRET"] = "test-secret-that-is-at-least-thirty-two-bytes"
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["TELEGRAM_WEBHOOK_SECRET"] = ""

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.models import (  # noqa: E402
    OwnerAccess,
    Pitch,
    Region,
    ScheduleRule,
    User,
    Venue,
)


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def seeded():
    with SessionLocal() as db:
        owner = User(role="owner", display_name="Owner", email="owner@test.local")
        customer = User(
            role="customer",
            display_name="Player One",
            phone="+998901111111",
            telegram_id=111111,
            preferred_locale="ru",
        )
        customer_two = User(
            role="customer",
            display_name="Player Two",
            phone="+998902222222",
            telegram_id=222222,
        )
        admin = User(
            role="admin",
            display_name="Admin",
            email="admin@test.local",
            admin_totp_secret="JBSWY3DPEHPK3PXP",
        )
        db.add_all([owner, customer, customer_two, admin])
        db.flush()
        access = OwnerAccess(
            email=owner.email,
            owner_user_id=owner.id,
            invited_by_id=admin.id,
            platform_fee_percent=Decimal("10.00"),
            provider_fee_payer="owner",
            payout_period_days=7,
        )
        region = Region(id=1, slug="nukus", name_ru="Нукус", name_kaa="Nókis")
        db.add_all([access, region])
        db.flush()
        venue = Venue(
            owner_id=owner.id,
            region_id=region.id,
            slug="test-arena",
            name_ru="Тест Арена",
            name_kaa="Test Arena",
            description_ru="Тестовое поле",
            description_kaa="Test maydanı",
            address_ru="Нукус",
            address_kaa="Nókis",
            latitude=Decimal("42.46"),
            longitude=Decimal("59.61"),
            phone="+998903333333",
            status="published",
            amenities=[],
        )
        db.add(venue)
        db.flush()
        pitch = Pitch(
            venue_id=venue.id,
            name_ru="Поле",
            name_kaa="Maydan",
            capacity="6x6",
            surface="artificial",
            roof="open",
        )
        db.add(pitch)
        db.flush()
        future_day = (datetime.now(UTC) + timedelta(days=2)).date()
        for hour in (18, 19, 20, 21):
            db.add(
                ScheduleRule(
                    pitch_id=pitch.id,
                    day_of_week=future_day.weekday(),
                    start_hour=hour,
                    price_uzs=200_000 + (hour - 18) * 10_000,
                )
            )
        db.commit()
        ids = {
            "owner": owner.id,
            "customer": customer.id,
            "customer_two": customer_two.id,
            "admin": admin.id,
            "pitch": pitch.id,
            "day": future_day,
        }
    return ids
