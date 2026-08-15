import asyncio
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.enums import OutboxStatus, PaymentStatus
from app.models import AuditLog, NotificationOutbox, Payment, User
from app.services.outbox import enqueue_notification

settings = get_settings()


async def deliver_outbox_batch(limit: int = 50) -> int:
    with SessionLocal() as db:
        items = db.scalars(
            select(NotificationOutbox)
            .where(
                NotificationOutbox.status.in_(
                    [OutboxStatus.PENDING.value, OutboxStatus.FAILED.value]
                ),
                NotificationOutbox.available_at <= datetime.now(UTC),
                NotificationOutbox.attempts < 10,
            )
            .order_by(NotificationOutbox.available_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for item in items:
            item.status = OutboxStatus.PROCESSING.value
        db.commit()

    delivered = 0
    for detached in items:
        with SessionLocal() as db:
            item = db.get(NotificationOutbox, detached.id)
            if not item:
                continue
            user = db.get(User, item.recipient_user_id)
            try:
                if (
                    item.channel == "telegram"
                    and user
                    and user.telegram_id
                    and settings.telegram_bot_token
                ):
                    text_value = render_message(item.template, item.locale, item.payload)
                    async with httpx.AsyncClient(timeout=10) as client:
                        response = await client.post(
                            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
                            json={"chat_id": user.telegram_id, "text": text_value},
                        )
                        response.raise_for_status()
                item.status = OutboxStatus.SENT.value
                item.last_error = None
                delivered += 1
            except Exception as exc:  # worker boundary: record and retry
                item.status = OutboxStatus.FAILED.value
                item.attempts += 1
                item.last_error = str(exc)[:2000]
                item.available_at = datetime.now(UTC) + timedelta(minutes=min(60, 2**item.attempts))
            db.commit()
    return delivered


def render_message(template: str, locale: str, payload: dict) -> str:
    messages = {
        "ru": {
            "booking_confirmed": "Бронь подтверждена. Код: {code}",
            "owner_new_booking": "Новая оплаченная бронь. Код: {code}",
            "booking_cancelled": "Бронь отменена. Возврат: {refund_amount_uzs} сум.",
            "payment_stuck": "Платёж требует сверки: {payment_id} ({provider}).",
        },
        "kaa": {
            "booking_confirmed": "Bron tastıyıqlandı. Kod: {code}",
            "owner_new_booking": "Jańa tólenǵen bron. Kod: {code}",
            "booking_cancelled": "Bron biykar etildi. Qaytarım: {refund_amount_uzs} sum.",
            "payment_stuck": "Tólemdi salıstırıw kerek: {payment_id} ({provider}).",
        },
    }
    return messages.get(locale, messages["kaa"]).get(template, template).format(**payload)


def find_stuck_payments() -> list[str]:
    with SessionLocal() as db:
        return [
            str(payment_id)
            for payment_id in db.scalars(
                select(Payment.id).where(
                    Payment.status == PaymentStatus.PENDING.value,
                    Payment.created_at < datetime.now(UTC) - timedelta(minutes=15),
                )
            ).all()
        ]


def reconcile_pending_payments() -> int:
    """Schedule provider checks and alert admins without trusting the web return page.

    Live provider status calls remain disabled until merchant credentials and provider
    canaries are configured. This durable state makes every unresolved payment visible.
    """
    now = datetime.now(UTC)
    with SessionLocal() as db:
        pending = db.scalars(
            select(Payment).where(
                Payment.status == PaymentStatus.PENDING.value,
                Payment.created_at < now - timedelta(minutes=15),
                Payment.reconciliation_status.is_distinct_from("requires_provider_check"),
                (Payment.last_reconciled_at.is_(None))
                | (Payment.last_reconciled_at < now - timedelta(minutes=15)),
            )
        ).all()
        admins = db.scalars(select(User).where(User.role == "admin")).all()
        for payment in pending:
            payment.last_reconciled_at = now
            payment.reconciliation_status = "requires_provider_check"
            db.add(
                AuditLog(
                    action="payment.reconciliation_required",
                    entity_type="payment",
                    entity_id=str(payment.id),
                    metadata_json={"provider": payment.provider, "status": payment.status},
                )
            )
            for admin in admins:
                enqueue_notification(
                    db,
                    user=admin,
                    template="payment_stuck",
                    payload={"payment_id": str(payment.id), "provider": payment.provider},
                    deduplication_key=f"payment:{payment.id}:stuck",
                )
        db.commit()
        return len(pending)


async def worker() -> None:
    cycles = 0
    while True:
        await deliver_outbox_batch()
        if cycles % 12 == 0:
            reconcile_pending_payments()
        cycles += 1
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(worker())
