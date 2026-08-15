import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    role: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True)
    email: Mapped[str | None] = mapped_column(String(320), index=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(2048))
    phone: Mapped[str | None] = mapped_column(String(16), unique=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    phone_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    preferred_locale: Mapped[str] = mapped_column(String(8), default="kaa", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    admin_mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    admin_totp_secret: Mapped[str | None] = mapped_column(String(64))


class OwnerAccess(Base, TimestampMixin):
    __tablename__ = "owner_access"

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    invited_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    platform_fee_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("10.00"), nullable=False
    )
    provider_fee_payer: Mapped[str] = mapped_column(String(16), default="owner", nullable=False)
    payout_period_days: Mapped[int] = mapped_column(Integer, default=7, nullable=False)
    refund_after_payout_policy: Mapped[str] = mapped_column(
        String(32), default="negative_balance", nullable=False
    )
    cancellation_policy: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=lambda: {
            "customer_early": {"refund_percent": 100, "before_hours": 24},
            "customer_late": {"refund_percent": 0},
            "reschedule": {"allowed_before_hours": 12, "fee_percent": 0},
            "weather": {"refund_percent": 100, "requires_owner_approval": True},
            "technical": {"refund_percent": 100},
            "owner": {"refund_percent": 100},
            "no_show": {"refund_percent": 0},
        },
        nullable=False,
    )

    owner: Mapped[User | None] = relationship(foreign_keys=[owner_user_id])


class Region(Base):
    __tablename__ = "regions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name_ru: Mapped[str] = mapped_column(String(160), nullable=False)
    name_kaa: Mapped[str] = mapped_column(String(160), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Venue(Base, TimestampMixin):
    __tablename__ = "venues"

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    region_id: Mapped[int] = mapped_column(ForeignKey("regions.id"), nullable=False)
    slug: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    name_ru: Mapped[str] = mapped_column(String(200), nullable=False)
    name_kaa: Mapped[str] = mapped_column(String(200), nullable=False)
    description_ru: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_kaa: Mapped[str] = mapped_column(Text, default="", nullable=False)
    address_ru: Mapped[str] = mapped_column(String(300), nullable=False)
    address_kaa: Mapped[str] = mapped_column(String(300), nullable=False)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    phone: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False, index=True)
    moderation_note: Mapped[str | None] = mapped_column(Text)
    amenities: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    owner: Mapped[User] = relationship()
    region: Mapped[Region] = relationship()
    pitches: Mapped[list["Pitch"]] = relationship(back_populates="venue")
    images: Mapped[list["VenueImage"]] = relationship(back_populates="venue")


class VenueImage(Base, TimestampMixin):
    __tablename__ = "venue_images"

    id: Mapped[uuid.UUID] = uuid_pk()
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"), nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    alt_ru: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    alt_kaa: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scan_status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)

    venue: Mapped[Venue] = relationship(back_populates="images")


class Pitch(Base, TimestampMixin):
    __tablename__ = "pitches"

    id: Mapped[uuid.UUID] = uuid_pk()
    venue_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("venues.id"), nullable=False, index=True)
    name_ru: Mapped[str] = mapped_column(String(160), nullable=False)
    name_kaa: Mapped[str] = mapped_column(String(160), nullable=False)
    capacity: Mapped[str] = mapped_column(String(16), nullable=False)
    surface: Mapped[str] = mapped_column(String(32), nullable=False)
    roof: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    venue: Mapped[Venue] = relationship(back_populates="pitches")
    schedules: Mapped[list["ScheduleRule"]] = relationship(back_populates="pitch")


class ScheduleRule(Base, TimestampMixin):
    __tablename__ = "schedule_rules"
    __table_args__ = (
        UniqueConstraint("pitch_id", "day_of_week", "start_hour", name="uq_schedule_slot"),
        CheckConstraint("day_of_week >= 0 AND day_of_week <= 6", name="ck_schedule_day"),
        CheckConstraint("start_hour >= 0 AND start_hour <= 23", name="ck_schedule_hour"),
        CheckConstraint("price_uzs >= 0", name="ck_schedule_price"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    pitch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitches.id"), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    start_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    price_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    pitch: Mapped[Pitch] = relationship(back_populates="schedules")


class ScheduleOverride(Base, TimestampMixin):
    __tablename__ = "schedule_overrides"
    __table_args__ = (
        UniqueConstraint("pitch_id", "date", "start_hour", name="uq_schedule_override"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    pitch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitches.id"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    start_hour: Mapped[int] = mapped_column(Integer, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False)
    price_uzs: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(300))


class BookingHold(Base, TimestampMixin):
    __tablename__ = "booking_holds"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_hold_idempotency"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    pitch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitches.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="held", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    total_amount_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)


class Booking(Base, TimestampMixin):
    __tablename__ = "bookings"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    pitch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitches.id"), nullable=False)
    hold_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("booking_holds.id"), unique=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    public_code: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)
    qr_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    gross_amount_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    platform_fee_percent_snapshot: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    platform_fee_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    provider_fee_payer_snapshot: Mapped[str] = mapped_column(String(16), nullable=False)
    provider_fee_uzs: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    owner_net_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    cancellation_policy_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    cancelled_reason: Mapped[str | None] = mapped_column(String(40))
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(24), default="web", nullable=False)

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    owner: Mapped[User] = relationship(foreign_keys=[owner_id])
    pitch: Mapped[Pitch] = relationship()


class BookingSlotLock(Base):
    __tablename__ = "booking_slot_locks"
    __table_args__ = (
        UniqueConstraint("pitch_id", "starts_at", name="uq_pitch_start_slot"),
        Index("ix_slot_lock_expiry", "expires_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    pitch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pitches.id"), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hold_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("booking_holds.id"), index=True)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bookings.id"), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    price_uzs_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("provider", "provider_transaction_id", name="uq_provider_transaction"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_payment_idempotency"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    hold_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("booking_holds.id"), nullable=False)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bookings.id"))
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_transaction_id: Mapped[str | None] = mapped_column(String(255))
    amount_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default="pending", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    performed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reconciliation_status: Mapped[str | None] = mapped_column(String(40))


class Refund(Base, TimestampMixin):
    __tablename__ = "refunds"
    __table_args__ = (
        UniqueConstraint("booking_id", "idempotency_key", name="uq_refund_idempotency"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    booking_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bookings.id"), nullable=False)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), nullable=False)
    amount_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    provider_refund_id: Mapped[str | None] = mapped_column(String(255))


class CommissionLedger(Base, TimestampMixin):
    __tablename__ = "commission_ledger"
    __table_args__ = (UniqueConstraint("booking_id", "entry_type", name="uq_booking_ledger_type"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bookings.id"))
    payout_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("payouts.id"))
    entry_type: Mapped[str] = mapped_column(String(40), nullable=False)
    amount_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_effect_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Payout(Base, TimestampMixin):
    __tablename__ = "payouts"
    __table_args__ = (
        UniqueConstraint("owner_id", "period_start", "period_end", name="uq_owner_payout_period"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    amount_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    opening_balance_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    closing_balance_uzs: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="draft", nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reference: Mapped[str | None] = mapped_column(String(255))


class NotificationOutbox(Base, TimestampMixin):
    __tablename__ = "notification_outbox"
    __table_args__ = (UniqueConstraint("deduplication_key", name="uq_outbox_dedup"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    recipient_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    channel: Mapped[str] = mapped_column(String(24), nullable=False)
    template: Mapped[str] = mapped_column(String(80), nullable=False)
    locale: Mapped[str] = mapped_column(String(8), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    deduplication_key: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(100), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TelegramLoginChallenge(Base):
    __tablename__ = "telegram_login_challenges"

    id: Mapped[uuid.UUID] = uuid_pk()
    public_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    phone: Mapped[str | None] = mapped_column(String(16))
    locale: Mapped[str] = mapped_column(String(8), default="kaa", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentCallbackEvent(Base):
    __tablename__ = "payment_callback_events"
    __table_args__ = (
        UniqueConstraint("provider", "external_event_key", name="uq_provider_callback_event"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    external_event_key: Mapped[str] = mapped_column(String(255), nullable=False)
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    response_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
