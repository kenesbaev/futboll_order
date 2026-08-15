import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.enums import BookingStatus, LedgerEntryType, PaymentStatus
from app.models import Booking, BookingSlotLock, CommissionLedger, Payment, Refund, User
from app.schemas import CancellationRequest
from app.services.outbox import booking_notification_key, enqueue_notification


def _refund_percent(booking: Booking, reason: str, actor_role: str) -> int:
    if actor_role in {"owner", "admin"} or reason in {"technical", "owner", "platform"}:
        return 100
    policy = booking.cancellation_policy_snapshot or {}
    if reason == "customer_early":
        hours_left = (booking.starts_at - datetime.now(UTC)).total_seconds() / 3600
        early = policy.get("customer_early", {})
        if hours_left >= int(early.get("before_hours", 24)):
            return int(early.get("refund_percent", 0))
        return int(policy.get("customer_late", {}).get("refund_percent", 0))
    return int(policy.get(reason, {}).get("refund_percent", 0))


def cancel_booking(
    db: Session,
    *,
    booking_id: uuid.UUID,
    actor: User,
    request: CancellationRequest,
) -> tuple[Booking, Refund | None]:
    booking = db.scalar(select(Booking).where(Booking.id == booking_id).with_for_update())
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if actor.role == "customer" and booking.user_id != actor.id:
        raise HTTPException(status_code=403, detail="Not your booking")
    if actor.role == "owner" and booking.owner_id != actor.id:
        raise HTTPException(status_code=403, detail="Not your venue booking")
    if booking.status in {
        BookingStatus.REFUND_PENDING.value,
        BookingStatus.REFUNDED.value,
        BookingStatus.CANCELLED_NO_REFUND.value,
        BookingStatus.COMPLETED.value,
        BookingStatus.NO_SHOW.value,
    }:
        return booking, db.scalar(select(Refund).where(Refund.booking_id == booking.id))

    refund_percent = _refund_percent(booking, request.reason, actor.role)
    refund_amount = int(
        (Decimal(booking.gross_amount_uzs) * Decimal(refund_percent) / Decimal(100)).quantize(
            Decimal("1"), ROUND_HALF_UP
        )
    )
    refund = None
    if refund_amount:
        payment = db.scalar(
            select(Payment).where(
                Payment.booking_id == booking.id,
                Payment.status == PaymentStatus.SUCCEEDED.value,
            )
        )
        if not payment:
            raise HTTPException(status_code=409, detail="Successful payment not found")
        refund = db.scalar(
            select(Refund).where(
                Refund.booking_id == booking.id,
                Refund.idempotency_key == request.idempotency_key,
            )
        )
        if not refund:
            refund = Refund(
                booking_id=booking.id,
                payment_id=payment.id,
                amount_uzs=refund_amount,
                reason=request.reason,
                status="pending",
                idempotency_key=request.idempotency_key,
            )
            db.add(refund)
        booking.status = BookingStatus.REFUND_PENDING.value
    else:
        booking.status = BookingStatus.CANCELLED_NO_REFUND.value
        db.execute(delete(BookingSlotLock).where(BookingSlotLock.booking_id == booking.id))

    booking.cancelled_reason = request.reason
    customer = db.get(User, booking.user_id)
    if customer:
        enqueue_notification(
            db,
            user=customer,
            template="booking_cancelled",
            payload={
                "booking_id": str(booking.id),
                "refund_amount_uzs": refund_amount,
                "reason": request.reason,
            },
            deduplication_key=booking_notification_key(booking.id, "cancelled", "customer"),
        )
    db.commit()
    db.refresh(booking)
    if refund:
        db.refresh(refund)
    return booking, refund


def complete_refund(
    db: Session,
    *,
    refund_id: uuid.UUID,
    provider_refund_id: str,
) -> Refund:
    refund = db.scalar(select(Refund).where(Refund.id == refund_id).with_for_update())
    if not refund:
        raise HTTPException(status_code=404, detail="Refund not found")
    if refund.status == "succeeded":
        return refund
    booking = db.get(Booking, refund.booking_id)
    payment = db.get(Payment, refund.payment_id)
    if not booking or not payment:
        raise HTTPException(status_code=409, detail="Refund references missing records")

    refund.status = "succeeded"
    refund.provider_refund_id = provider_refund_id
    booking.status = BookingStatus.REFUNDED.value
    payment.status = PaymentStatus.REFUNDED.value
    payment.cancelled_at = datetime.now(UTC)
    db.execute(delete(BookingSlotLock).where(BookingSlotLock.booking_id == booking.id))

    existing = db.scalar(
        select(CommissionLedger).where(
            CommissionLedger.booking_id == booking.id,
            CommissionLedger.entry_type == LedgerEntryType.REFUND.value,
        )
    )
    if not existing:
        # This negative balance remains visible even when the original booking was already paid out.
        db.add(
            CommissionLedger(
                owner_id=booking.owner_id,
                booking_id=booking.id,
                entry_type=LedgerEntryType.REFUND.value,
                amount_uzs=refund.amount_uzs,
                balance_effect_uzs=-min(refund.amount_uzs, booking.owner_net_uzs),
                details={"refund_id": str(refund.id), "after_payout_policy": "negative_balance"},
            )
        )
    db.commit()
    db.refresh(refund)
    return refund
