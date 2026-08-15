import hashlib
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.enums import (
    BookingStatus,
    LedgerEntryType,
    ModerationStatus,
    PaymentProvider,
    PaymentStatus,
)
from app.models import (
    Booking,
    BookingHold,
    BookingSlotLock,
    CommissionLedger,
    OwnerAccess,
    Payment,
    Pitch,
    ScheduleOverride,
    ScheduleRule,
    User,
    Venue,
)
from app.schemas import AvailabilitySlot, HoldCreate, PaymentCheckout
from app.security import hash_token, random_token
from app.services.outbox import booking_notification_key, enqueue_notification

LOCAL_TZ = ZoneInfo("Asia/Tashkent")
settings = get_settings()


def local_slot(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=LOCAL_TZ).astimezone(UTC)


def _advisory_lock(db: Session, pitch_id: uuid.UUID, starts_at: datetime) -> None:
    if db.bind and db.bind.dialect.name == "postgresql":
        lock_key = f"{pitch_id}:{starts_at.isoformat()}"
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": lock_key}
        )


def _rules_for_date(db: Session, pitch_id: uuid.UUID, day: date) -> dict[int, int]:
    rules = db.scalars(
        select(ScheduleRule).where(
            ScheduleRule.pitch_id == pitch_id,
            ScheduleRule.day_of_week == day.weekday(),
            ScheduleRule.is_available.is_(True),
        )
    ).all()
    prices = {rule.start_hour: rule.price_uzs for rule in rules}
    overrides = db.scalars(
        select(ScheduleOverride).where(
            ScheduleOverride.pitch_id == pitch_id,
            ScheduleOverride.date == day,
        )
    ).all()
    for override in overrides:
        if not override.is_available:
            prices.pop(override.start_hour, None)
        elif override.price_uzs is not None:
            prices[override.start_hour] = override.price_uzs
    return prices


def get_availability(db: Session, pitch_id: uuid.UUID, day: date) -> list[AvailabilitySlot]:
    pitch = db.scalar(
        select(Pitch)
        .join(Pitch.venue)
        .where(
            Pitch.id == pitch_id,
            Pitch.is_active.is_(True),
            Venue.status == ModerationStatus.PUBLISHED.value,
        )
    )
    if not pitch:
        raise HTTPException(status_code=404, detail="Pitch not found")

    prices = _rules_for_date(db, pitch_id, day)
    now = datetime.now(UTC)
    starts = [local_slot(day, hour) for hour in prices]
    occupied = set(
        db.scalars(
            select(BookingSlotLock.starts_at).where(
                BookingSlotLock.pitch_id == pitch_id,
                BookingSlotLock.starts_at.in_(starts),
                (BookingSlotLock.booking_id.is_not(None)) | (BookingSlotLock.expires_at > now),
            )
        ).all()
    )
    return [
        AvailabilitySlot(
            starts_at=start,
            ends_at=start + timedelta(hours=1),
            price_uzs=prices[hour],
            available=start not in occupied and start > now,
            unavailable_reason=(
                "occupied" if start in occupied else "past" if start <= now else None
            ),
        )
        for hour in sorted(prices)
        for start in [local_slot(day, hour)]
    ]


def create_hold(db: Session, user: User, request: HoldCreate) -> BookingHold:
    existing = db.scalar(
        select(BookingHold).where(
            BookingHold.user_id == user.id,
            BookingHold.idempotency_key == request.idempotency_key,
        )
    )
    if existing:
        return existing

    pitch = db.scalar(
        select(Pitch)
        .options(joinedload(Pitch.venue))
        .join(Pitch.venue)
        .where(
            Pitch.id == request.pitch_id,
            Pitch.is_active.is_(True),
            Venue.status == ModerationStatus.PUBLISHED.value,
        )
    )
    if not pitch:
        raise HTTPException(status_code=404, detail="Pitch not found")

    prices = _rules_for_date(db, request.pitch_id, request.date)
    if any(hour not in prices for hour in request.hours):
        raise HTTPException(status_code=409, detail="One or more hours are not available for sale")

    now = datetime.now(UTC)
    starts = [local_slot(request.date, hour) for hour in request.hours]
    if any(start <= now for start in starts):
        raise HTTPException(status_code=409, detail="Cannot hold a past slot")

    try:
        for start in starts:
            _advisory_lock(db, request.pitch_id, start)

        db.execute(
            delete(BookingSlotLock).where(
                BookingSlotLock.pitch_id == request.pitch_id,
                BookingSlotLock.starts_at.in_(starts),
                BookingSlotLock.booking_id.is_(None),
                BookingSlotLock.expires_at <= now,
            )
        )
        conflict = db.scalar(
            select(BookingSlotLock.id).where(
                BookingSlotLock.pitch_id == request.pitch_id,
                BookingSlotLock.starts_at.in_(starts),
            )
        )
        if conflict:
            db.rollback()
            raise HTTPException(status_code=409, detail="A selected slot is already held or booked")

        expires_at = now + timedelta(minutes=settings.hold_minutes)
        hold = BookingHold(
            user_id=user.id,
            pitch_id=request.pitch_id,
            status=BookingStatus.HELD.value,
            expires_at=expires_at,
            total_amount_uzs=sum(prices[hour] for hour in request.hours),
            idempotency_key=request.idempotency_key,
        )
        db.add(hold)
        db.flush()
        for hour, start in zip(request.hours, starts, strict=True):
            db.add(
                BookingSlotLock(
                    pitch_id=request.pitch_id,
                    starts_at=start,
                    hold_id=hold.id,
                    expires_at=expires_at,
                    price_uzs_snapshot=prices[hour],
                )
            )
        db.commit()
        db.refresh(hold)
        return hold
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="A selected slot is already held or booked"
        ) from exc


def create_checkout(db: Session, user: User, request: PaymentCheckout) -> tuple[Payment, str]:
    existing = db.scalar(
        select(Payment).where(
            Payment.user_id == user.id,
            Payment.idempotency_key == request.idempotency_key,
        )
    )
    if existing:
        return existing, _payment_redirect(existing, user.preferred_locale)

    hold = db.scalar(
        select(BookingHold).where(
            BookingHold.id == request.hold_id,
            BookingHold.user_id == user.id,
        )
    )
    if not hold:
        raise HTTPException(status_code=404, detail="Hold not found")
    if hold.expires_at <= datetime.now(UTC):
        hold.status = BookingStatus.EXPIRED.value
        db.commit()
        raise HTTPException(status_code=409, detail="Hold expired")
    if request.provider != PaymentProvider.SANDBOX.value:
        enabled = {
            PaymentProvider.PAYME.value: settings.payme_enabled,
            PaymentProvider.CLICK.value: settings.click_enabled,
        }[request.provider]
        if not enabled:
            raise HTTPException(status_code=503, detail=f"{request.provider} is not configured")
    if request.provider == PaymentProvider.SANDBOX.value and settings.is_production:
        raise HTTPException(status_code=404, detail="Provider not found")

    payment = Payment(
        user_id=user.id,
        hold_id=hold.id,
        provider=request.provider,
        amount_uzs=hold.total_amount_uzs,
        status=PaymentStatus.PENDING.value,
        idempotency_key=request.idempotency_key,
    )
    hold.status = BookingStatus.PAYMENT_PENDING.value
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment, _payment_redirect(payment, user.preferred_locale)


def _payment_redirect(payment: Payment, locale: str = "kaa") -> str:
    if payment.provider == PaymentProvider.SANDBOX.value:
        safe_locale = locale if locale in {"ru", "kaa"} else "kaa"
        return f"{settings.public_web_url}/{safe_locale}/payment/sandbox?payment={payment.id}"
    if payment.provider == PaymentProvider.PAYME.value:
        return (
            f"https://checkout.paycom.uz/{settings.payme_merchant_id}"
            f"?account.order_id={payment.id}&amount={payment.amount_uzs * 100}"
        )
    return (
        "https://my.click.uz/services/pay?"
        f"service_id={settings.click_service_id}&merchant_id={settings.click_merchant_id}"
        f"&amount={payment.amount_uzs}&transaction_param={payment.id}"
    )


def _money_percent(amount: int, percent: Decimal) -> int:
    return int((Decimal(amount) * percent / Decimal(100)).quantize(Decimal("1"), ROUND_HALF_UP))


def confirm_payment(
    db: Session,
    *,
    payment_id: uuid.UUID,
    provider_transaction_id: str,
    amount_uzs: int,
    provider_payload: dict,
    provider_fee_uzs: int = 0,
) -> tuple[Payment, Booking | None, str | None]:
    payment = db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    if payment.status == PaymentStatus.SUCCEEDED.value:
        booking = db.get(Booking, payment.booking_id) if payment.booking_id else None
        return payment, booking, None
    if payment.amount_uzs != amount_uzs:
        raise HTTPException(status_code=409, detail="Payment amount mismatch")
    if (
        payment.provider_transaction_id
        and payment.provider_transaction_id != provider_transaction_id
    ):
        raise HTTPException(status_code=409, detail="Provider transaction mismatch")

    locks = db.scalars(
        select(BookingSlotLock)
        .where(BookingSlotLock.hold_id == payment.hold_id)
        .order_by(BookingSlotLock.starts_at)
    ).all()
    hold = db.get(BookingHold, payment.hold_id)
    if not hold:
        raise HTTPException(status_code=409, detail="Hold missing")

    starts = [item.starts_at for item in locks]
    for start in starts:
        _advisory_lock(db, hold.pitch_id, start)
    locks = db.scalars(
        select(BookingSlotLock)
        .where(BookingSlotLock.hold_id == payment.hold_id)
        .order_by(BookingSlotLock.starts_at)
        .with_for_update()
    ).all()
    if not locks:
        payment.status = PaymentStatus.CONFLICT_REFUND_PENDING.value
        payment.provider_transaction_id = provider_transaction_id
        payment.provider_payload = provider_payload
        payment.last_reconciled_at = datetime.now(UTC)
        payment.reconciliation_status = "late_payment_refund_required"
        db.commit()
        return payment, None, None

    pitch = db.scalar(
        select(Pitch).options(joinedload(Pitch.venue)).where(Pitch.id == hold.pitch_id)
    )
    if not pitch:
        raise HTTPException(status_code=409, detail="Pitch missing")
    owner_access = db.scalar(
        select(OwnerAccess).where(OwnerAccess.owner_user_id == pitch.venue.owner_id)
    )
    if not owner_access:
        raise HTTPException(status_code=409, detail="Owner financial settings missing")

    platform_fee = _money_percent(payment.amount_uzs, owner_access.platform_fee_percent)
    owner_provider_fee = provider_fee_uzs if owner_access.provider_fee_payer == "owner" else 0
    owner_net = payment.amount_uzs - platform_fee - owner_provider_fee
    public_code = f"SG{secrets.randbelow(100_000_000):08d}"
    qr_token = random_token(36)
    booking = Booking(
        user_id=payment.user_id,
        owner_id=pitch.venue.owner_id,
        pitch_id=pitch.id,
        hold_id=hold.id,
        status=BookingStatus.PAID.value,
        public_code=public_code,
        qr_token_hash=hash_token(qr_token),
        starts_at=locks[0].starts_at,
        ends_at=locks[-1].starts_at + timedelta(hours=1),
        gross_amount_uzs=payment.amount_uzs,
        platform_fee_percent_snapshot=owner_access.platform_fee_percent,
        platform_fee_uzs=platform_fee,
        provider_fee_payer_snapshot=owner_access.provider_fee_payer,
        provider_fee_uzs=provider_fee_uzs,
        owner_net_uzs=owner_net,
        cancellation_policy_snapshot=owner_access.cancellation_policy,
    )
    db.add(booking)
    db.flush()
    for item in locks:
        item.booking_id = booking.id
        item.expires_at = None

    payment.status = PaymentStatus.SUCCEEDED.value
    payment.provider_transaction_id = provider_transaction_id
    payment.provider_payload = provider_payload
    payment.performed_at = datetime.now(UTC)
    payment.booking_id = booking.id
    payment.last_reconciled_at = datetime.now(UTC)
    payment.reconciliation_status = "confirmed_by_provider_callback"
    hold.status = BookingStatus.PAID.value

    ledger_rows = [
        (LedgerEntryType.BOOKING_GROSS.value, payment.amount_uzs, payment.amount_uzs),
        (LedgerEntryType.PLATFORM_COMMISSION.value, platform_fee, -platform_fee),
    ]
    if owner_provider_fee:
        ledger_rows.append(
            (LedgerEntryType.PROVIDER_FEE.value, provider_fee_uzs, -provider_fee_uzs)
        )
    for entry_type, amount, effect in ledger_rows:
        db.add(
            CommissionLedger(
                owner_id=booking.owner_id,
                booking_id=booking.id,
                entry_type=entry_type,
                amount_uzs=amount,
                balance_effect_uzs=effect,
                details={"payment_id": str(payment.id)},
            )
        )

    customer = db.get(User, booking.user_id)
    owner = db.get(User, booking.owner_id)
    if customer:
        enqueue_notification(
            db,
            user=customer,
            template="booking_confirmed",
            payload={"booking_id": str(booking.id), "code": booking.public_code},
            deduplication_key=booking_notification_key(booking.id, "confirmed", "customer"),
        )
    if owner and owner.telegram_id:
        enqueue_notification(
            db,
            user=owner,
            template="owner_new_booking",
            payload={"booking_id": str(booking.id), "code": booking.public_code},
            deduplication_key=booking_notification_key(booking.id, "confirmed", "owner"),
        )
    db.commit()
    db.refresh(payment)
    db.refresh(booking)
    return payment, booking, qr_token


def rotate_qr_token(db: Session, booking: Booking) -> str:
    token = random_token(36)
    booking.qr_token_hash = hash_token(token)
    db.commit()
    return token


def check_in_booking(db: Session, owner: User, qr_token: str) -> Booking:
    token_hash = hash_token(qr_token)
    booking = db.scalar(
        select(Booking).where(
            Booking.owner_id == owner.id,
            Booking.qr_token_hash == token_hash,
            Booking.status == BookingStatus.PAID.value,
        )
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Valid booking QR not found")
    booking.status = BookingStatus.CHECKED_IN.value
    booking.checked_in_at = datetime.now(UTC)
    booking.qr_token_hash = hashlib.sha256(random_token().encode()).hexdigest()
    db.commit()
    db.refresh(booking)
    return booking
