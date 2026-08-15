from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.db import SessionLocal
from app.jobs import reconcile_pending_payments
from app.models import (
    Booking,
    BookingSlotLock,
    CommissionLedger,
    NotificationOutbox,
    Payment,
    Payout,
    Refund,
    User,
)
from app.schemas import CancellationRequest, HoldCreate, PaymentCheckout
from app.services.booking import check_in_booking, confirm_payment, create_checkout, create_hold
from app.services.cancellation import cancel_booking, complete_refund
from app.services.finance import owner_summary


def _hold(db, user, seeded, hours, key):
    return create_hold(
        db,
        user,
        HoldCreate(
            pitch_id=seeded["pitch"],
            date=seeded["day"],
            hours=hours,
            idempotency_key=key,
        ),
    )


def _paid_booking(db, user, seeded, key="payment-key-123"):
    hold = _hold(db, user, seeded, [18, 19], "hold-key-123")
    payment, _redirect = create_checkout(
        db,
        user,
        PaymentCheckout(hold_id=hold.id, provider="sandbox", idempotency_key=key),
    )
    return confirm_payment(
        db,
        payment_id=payment.id,
        provider_transaction_id=f"sandbox-{payment.id}",
        amount_uzs=payment.amount_uzs,
        provider_payload={"verified": True},
        provider_fee_uzs=5_000,
    )


def test_active_hold_prevents_double_booking(seeded):
    with SessionLocal() as db:
        first = db.get(User, seeded["customer"])
        second = db.get(User, seeded["customer_two"])
        _hold(db, first, seeded, [18], "first-hold-key")
        with pytest.raises(HTTPException) as error:
            _hold(db, second, seeded, [18], "second-hold-key")
        assert error.value.status_code == 409


def test_simultaneous_clients_get_exactly_one_hold(seeded):
    barrier = Barrier(2)

    def compete(user_key: str, idempotency_key: str) -> str:
        with SessionLocal() as db:
            user = db.get(User, seeded[user_key])
            barrier.wait()
            try:
                _hold(db, user, seeded, [21], idempotency_key)
                return "created"
            except HTTPException as exc:
                assert exc.status_code == 409
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(
            pool.map(
                lambda args: compete(*args),
                [("customer", "parallel-hold-one"), ("customer_two", "parallel-hold-two")],
            )
        )
    assert sorted(outcomes) == ["conflict", "created"]


def test_expired_hold_immediately_stops_blocking(seeded):
    with SessionLocal() as db:
        first = db.get(User, seeded["customer"])
        second = db.get(User, seeded["customer_two"])
        expired = _hold(db, first, seeded, [18], "expiring-hold-key")
        past = datetime.now(UTC) - timedelta(seconds=1)
        expired.expires_at = past
        for lock in db.scalars(
            select(BookingSlotLock).where(BookingSlotLock.hold_id == expired.id)
        ):
            lock.expires_at = past
        db.commit()
        replacement = _hold(db, second, seeded, [18], "replacement-hold-key")
        assert replacement.user_id == second.id


def test_return_page_cannot_confirm_and_callback_is_idempotent(seeded):
    with SessionLocal() as db:
        customer = db.get(User, seeded["customer"])
        hold = _hold(db, customer, seeded, [18, 19], "return-page-hold")
        payment, redirect = create_checkout(
            db,
            customer,
            PaymentCheckout(
                hold_id=hold.id,
                provider="sandbox",
                idempotency_key="return-page-payment",
            ),
        )
        assert "/ru/payment/sandbox" in redirect
        assert payment.status == "pending"
        assert db.scalar(select(func.count()).select_from(Booking)) == 0

        payment, booking, qr = confirm_payment(
            db,
            payment_id=payment.id,
            provider_transaction_id=f"sandbox-{payment.id}",
            amount_uzs=payment.amount_uzs,
            provider_payload={"verified": True},
        )
        again, same_booking, second_qr = confirm_payment(
            db,
            payment_id=payment.id,
            provider_transaction_id=f"sandbox-{payment.id}",
            amount_uzs=payment.amount_uzs,
            provider_payload={"verified": True},
        )
        assert payment.status == again.status == "succeeded"
        assert booking.id == same_booking.id
        assert qr and second_qr is None
        assert db.scalar(select(func.count()).select_from(Booking)) == 1
        assert db.scalar(select(func.count()).select_from(CommissionLedger)) == 2


def test_late_payment_after_slot_replacement_requires_refund(seeded):
    with SessionLocal() as db:
        first = db.get(User, seeded["customer"])
        second = db.get(User, seeded["customer_two"])
        hold = _hold(db, first, seeded, [18], "late-first-hold")
        payment, _ = create_checkout(
            db,
            first,
            PaymentCheckout(
                hold_id=hold.id,
                provider="sandbox",
                idempotency_key="late-first-payment",
            ),
        )
        past = datetime.now(UTC) - timedelta(seconds=1)
        hold.expires_at = past
        for lock in db.scalars(select(BookingSlotLock).where(BookingSlotLock.hold_id == hold.id)):
            lock.expires_at = past
        db.commit()
        _hold(db, second, seeded, [18], "late-second-hold")
        payment, booking, qr = confirm_payment(
            db,
            payment_id=payment.id,
            provider_transaction_id="late-provider-transaction",
            amount_uzs=payment.amount_uzs,
            provider_payload={"verified": True},
        )
        assert payment.status == "conflict_refund_pending"
        assert payment.reconciliation_status == "late_payment_refund_required"
        assert booking is None and qr is None


def test_scheduled_reconciliation_alerts_on_stuck_payment(seeded):
    with SessionLocal() as db:
        customer = db.get(User, seeded["customer"])
        hold = _hold(db, customer, seeded, [20], "stuck-payment-hold")
        payment, _ = create_checkout(
            db,
            customer,
            PaymentCheckout(
                hold_id=hold.id,
                provider="sandbox",
                idempotency_key="stuck-payment-checkout",
            ),
        )
        payment.created_at = datetime.now(UTC) - timedelta(minutes=20)
        payment_id = payment.id
        db.commit()
    assert reconcile_pending_payments() == 1
    assert reconcile_pending_payments() == 0
    with SessionLocal() as db:
        payment = db.get(Payment, payment_id)
        assert payment.reconciliation_status == "requires_provider_check"
        assert db.scalar(select(func.count()).select_from(NotificationOutbox)) == 1


def test_qr_is_single_use_and_refund_creates_negative_owner_balance(seeded):
    with SessionLocal() as db:
        customer = db.get(User, seeded["customer"])
        owner = db.get(User, seeded["owner"])
        _payment, booking, qr = _paid_booking(db, customer, seeded)
        checked_in = check_in_booking(db, owner, qr)
        assert checked_in.status == "checked_in"
        with pytest.raises(HTTPException):
            check_in_booking(db, owner, qr)

        booking.status = "paid"
        payout = Payout(
            owner_id=owner.id,
            period_start=seeded["day"] - timedelta(days=7),
            period_end=seeded["day"],
            amount_uzs=booking.owner_net_uzs,
            opening_balance_uzs=booking.owner_net_uzs,
            closing_balance_uzs=0,
            status="paid",
            paid_at=datetime.now(UTC),
            reference="test-payout",
        )
        db.add(payout)
        db.flush()
        db.add(
            CommissionLedger(
                owner_id=owner.id,
                payout_id=payout.id,
                entry_type="payout",
                amount_uzs=booking.owner_net_uzs,
                balance_effect_uzs=-booking.owner_net_uzs,
                details={"reference": "test-payout"},
            )
        )
        db.commit()
        booking, refund = cancel_booking(
            db,
            booking_id=booking.id,
            actor=owner,
            request=CancellationRequest(reason="technical", idempotency_key="refund-key-123"),
        )
        assert booking.status == "refund_pending"
        assert refund.amount_uzs == booking.gross_amount_uzs
        _booking_again, refund_again = cancel_booking(
            db,
            booking_id=booking.id,
            actor=owner,
            request=CancellationRequest(reason="technical", idempotency_key="different-retry-key"),
        )
        assert refund_again.id == refund.id
        assert db.scalar(select(func.count()).select_from(Refund)) == 1
        complete_refund(db, refund_id=refund.id, provider_refund_id="refund-provider-1")
        assert db.get(Refund, refund.id).status == "succeeded"
        summary = owner_summary(db, owner.id)
        assert summary.owner_balance_uzs < 0
        assert db.scalar(select(func.count()).select_from(Payment)) == 1
