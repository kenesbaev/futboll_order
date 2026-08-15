from decimal import Decimal

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.enums import ModerationStatus, UserRole
from app.models import OwnerAccess, Pitch, Region, ScheduleRule, User, Venue, VenueImage


def seed() -> None:
    if get_settings().is_production:
        raise RuntimeError("Demo seed is disabled in production")
    with SessionLocal() as db:
        region = db.scalar(select(Region).where(Region.slug == "nukus"))
        if not region:
            region = Region(id=1, slug="nukus", name_ru="Нукус", name_kaa="Nókis")
            db.add(region)

        admin = db.scalar(select(User).where(User.email == "demo-admin@stadiongo.local"))
        if not admin:
            admin = User(
                role=UserRole.ADMIN.value,
                email="demo-admin@stadiongo.local",
                display_name="StadionGo Admin",
                preferred_locale="ru",
                admin_mfa_enabled=True,
                admin_totp_secret="JBSWY3DPEHPK3PXP",
            )
            db.add(admin)

        owner = db.scalar(select(User).where(User.email == "demo-owner@stadiongo.local"))
        if not owner:
            owner = User(
                role=UserRole.OWNER.value,
                email="demo-owner@stadiongo.local",
                google_sub="demo-owner-google-sub",
                display_name="Aral Arena",
                preferred_locale="kaa",
            )
            db.add(owner)

        customer = db.scalar(select(User).where(User.email == "demo-customer@stadiongo.local"))
        if not customer:
            customer = User(
                role=UserRole.CUSTOMER.value,
                email="demo-customer@stadiongo.local",
                display_name="Demo Player",
                phone="+998901234567",
                telegram_id=100000001,
                preferred_locale="ru",
            )
            db.add(customer)
        db.flush()

        access = db.scalar(select(OwnerAccess).where(OwnerAccess.email == owner.email))
        if not access:
            db.add(
                OwnerAccess(
                    email=owner.email,
                    owner_user_id=owner.id,
                    invited_by_id=admin.id,
                    platform_fee_percent=Decimal("10.00"),
                    provider_fee_payer="owner",
                    payout_period_days=7,
                )
            )

        venue = db.scalar(select(Venue).where(Venue.slug == "aral-arena"))
        if not venue:
            venue = Venue(
                owner_id=owner.id,
                region_id=region.id,
                slug="aral-arena",
                name_ru="Aral Arena",
                name_kaa="Aral Arena",
                description_ru="Современное поле с вечерним освещением и раздевалкой.",
                description_kaa=(
                    "Keshki jaqtılandırıwı hám kiyim almastırıw bólimi bar zamanagóy maydan."
                ),
                address_ru="Нукус, улица Амира Темура, 12",
                address_kaa="Nókis, Amir Temur kóshesi, 12",
                latitude=Decimal("42.461100"),
                longitude=Decimal("59.616600"),
                phone="+998901112233",
                status=ModerationStatus.PUBLISHED.value,
                amenities=["lighting", "changing_room", "parking", "shower"],
            )
            db.add(venue)
            db.flush()
            db.add(
                VenueImage(
                    venue_id=venue.id,
                    url="https://images.unsplash.com/photo-1574629810360-7efbbe195018?auto=format&fit=crop&w=1400&q=85",
                    alt_ru="Футбольное поле Aral Arena",
                    alt_kaa="Aral Arena futbol maydanı",
                    scan_status="clean",
                    byte_size=350000,
                    mime_type="image/jpeg",
                )
            )
            pitch = Pitch(
                venue_id=venue.id,
                name_ru="Основное поле",
                name_kaa="Tiykarǵı maydan",
                capacity="6x6",
                surface="artificial",
                roof="open",
            )
            db.add(pitch)
            db.flush()
            for day in range(7):
                for hour, price in ((18, 220000), (19, 240000), (20, 240000), (21, 220000)):
                    db.add(
                        ScheduleRule(
                            pitch_id=pitch.id,
                            day_of_week=day,
                            start_hour=hour,
                            price_uzs=price,
                        )
                    )
        db.commit()


if __name__ == "__main__":
    seed()
