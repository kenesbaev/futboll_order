import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import NotificationOutbox, User


def enqueue_notification(
    db: Session,
    *,
    user: User,
    template: str,
    payload: dict,
    deduplication_key: str,
    channel: str = "telegram",
    available_at: datetime | None = None,
) -> NotificationOutbox:
    item = NotificationOutbox(
        recipient_user_id=user.id,
        channel=channel,
        template=template,
        locale=user.preferred_locale,
        payload=payload,
        deduplication_key=deduplication_key,
        available_at=available_at or datetime.now(UTC),
    )
    db.add(item)
    return item


def booking_notification_key(booking_id: uuid.UUID, event: str, recipient: str) -> str:
    return f"booking:{booking_id}:{event}:{recipient}"
