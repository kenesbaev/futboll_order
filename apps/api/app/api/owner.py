import uuid
from datetime import UTC, date, datetime
from io import BytesIO

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import require_roles
from app.enums import BookingStatus, ModerationStatus, PaymentProvider, PaymentStatus, UserRole
from app.models import (
    AuditLog,
    Booking,
    BookingSlotLock,
    Payment,
    Payout,
    Pitch,
    ScheduleOverride,
    ScheduleRule,
    User,
    Venue,
)
from app.schemas import (
    BookingStatusWrite,
    CancellationRequest,
    CheckInRequest,
    FinancialSummary,
    HoldCreate,
    ManualHoldCreate,
    PitchCreate,
    ScheduleOverrideWrite,
    ScheduleSlotWrite,
    VenueCreate,
)
from app.services.booking import check_in_booking, confirm_payment, create_hold, local_slot
from app.services.cancellation import cancel_booking
from app.services.finance import owner_summary

router = APIRouter(prefix="/owner", tags=["owner"])
settings = get_settings()


@router.get("/venues")
def owner_venues(
    owner: User = Depends(require_roles(UserRole.OWNER)), db: Session = Depends(get_db)
) -> list[dict]:
    venues = db.scalars(
        select(Venue).where(Venue.owner_id == owner.id).order_by(Venue.created_at.desc())
    ).all()
    return [
        {
            "id": item.id,
            "slug": item.slug,
            "name_ru": item.name_ru,
            "name_kaa": item.name_kaa,
            "status": item.status,
        }
        for item in venues
    ]


@router.post("/venues")
def create_venue(
    payload: VenueCreate,
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    if db.scalar(select(Venue.id).where(Venue.slug == payload.slug)):
        raise HTTPException(status_code=409, detail="Slug already exists")
    venue = Venue(owner_id=owner.id, status=ModerationStatus.DRAFT.value, **payload.model_dump())
    db.add(venue)
    db.commit()
    db.refresh(venue)
    return {"id": venue.id, "status": venue.status}


@router.post("/venues/{venue_id}/submit")
def submit_venue(
    venue_id: uuid.UUID,
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    venue = db.scalar(select(Venue).where(Venue.id == venue_id, Venue.owner_id == owner.id))
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")
    if not db.scalar(select(Pitch.id).where(Pitch.venue_id == venue.id)):
        raise HTTPException(status_code=409, detail="Add at least one pitch")
    venue.status = ModerationStatus.PENDING_REVIEW.value
    venue.moderation_note = None
    db.commit()
    return {"id": venue.id, "status": venue.status}


@router.post("/venues/{venue_id}/pitches")
def create_pitch(
    venue_id: uuid.UUID,
    payload: PitchCreate,
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    venue = db.scalar(select(Venue).where(Venue.id == venue_id, Venue.owner_id == owner.id))
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")
    pitch = Pitch(venue_id=venue.id, **payload.model_dump())
    db.add(pitch)
    db.commit()
    db.refresh(pitch)
    return {"id": pitch.id}


@router.post("/venues/{venue_id}/photos/validate")
async def validate_photo(
    venue_id: uuid.UUID,
    photo: UploadFile = File(),
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    venue = db.scalar(select(Venue).where(Venue.id == venue_id, Venue.owner_id == owner.id))
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")
    allowed = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
    if photo.content_type not in allowed:
        raise HTTPException(status_code=415, detail="Only JPEG, PNG and WebP are allowed")
    data = await photo.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Photo exceeds configured size limit")
    try:
        image = Image.open(BytesIO(data))
        width, height = image.size
        image.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=422, detail="Invalid or unsafe image") from exc
    if image.format != allowed[photo.content_type] or width < 640 or height < 360:
        raise HTTPException(status_code=422, detail="Image format or dimensions are invalid")
    return {
        "accepted": True,
        "byte_size": len(data),
        "mime_type": photo.content_type,
        "width": width,
        "height": height,
        "next_step": "virus_scan_and_object_storage",
    }


@router.put("/pitches/{pitch_id}/schedule")
def replace_schedule(
    pitch_id: uuid.UUID,
    slots: list[ScheduleSlotWrite],
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    pitch = db.scalar(
        select(Pitch).join(Pitch.venue).where(Pitch.id == pitch_id, Venue.owner_id == owner.id)
    )
    if not pitch:
        raise HTTPException(status_code=404, detail="Pitch not found")
    db.execute(delete(ScheduleRule).where(ScheduleRule.pitch_id == pitch.id))
    for slot in slots:
        db.add(ScheduleRule(pitch_id=pitch.id, **slot.model_dump()))
    db.commit()
    return {"count": len(slots)}


@router.put("/pitches/{pitch_id}/overrides/{day}")
def replace_date_overrides(
    pitch_id: uuid.UUID,
    day: date,
    overrides: list[ScheduleOverrideWrite],
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    pitch = db.scalar(
        select(Pitch).join(Pitch.venue).where(Pitch.id == pitch_id, Venue.owner_id == owner.id)
    )
    if not pitch:
        raise HTTPException(status_code=404, detail="Pitch not found")
    unavailable_hours = [item.start_hour for item in overrides if not item.is_available]
    if unavailable_hours:
        occupied = db.scalar(
            select(BookingSlotLock.id).where(
                BookingSlotLock.pitch_id == pitch.id,
                BookingSlotLock.starts_at.in_(
                    [local_slot(day, hour) for hour in unavailable_hours]
                ),
                BookingSlotLock.booking_id.is_not(None),
            )
        )
        if occupied:
            raise HTTPException(
                status_code=409,
                detail="Cancel and refund the paid booking before closing this slot",
            )
    db.execute(
        delete(ScheduleOverride).where(
            ScheduleOverride.pitch_id == pitch.id,
            ScheduleOverride.date == day,
        )
    )
    for item in overrides:
        db.add(ScheduleOverride(pitch_id=pitch.id, date=day, **item.model_dump()))
    db.commit()
    return {"date": day, "count": len(overrides)}


@router.get("/bookings")
def bookings(
    owner: User = Depends(require_roles(UserRole.OWNER)), db: Session = Depends(get_db)
) -> list[dict]:
    rows = db.scalars(
        select(Booking).where(Booking.owner_id == owner.id).order_by(Booking.starts_at.desc())
    ).all()
    now = datetime.now(UTC)
    result = []
    for booking in rows:
        customer = db.get(User, booking.user_id)
        show_phone = booking.ends_at > now and booking.status not in {
            BookingStatus.COMPLETED.value,
            BookingStatus.NO_SHOW.value,
            BookingStatus.REFUNDED.value,
        }
        phone = customer.phone if customer and show_phone else "***-**-**"
        result.append(
            {
                "id": booking.id,
                "code": booking.public_code,
                "status": booking.status,
                "starts_at": booking.starts_at,
                "ends_at": booking.ends_at,
                "customer_name": customer.display_name if customer else "—",
                "customer_phone": phone,
                "amount_uzs": booking.gross_amount_uzs,
                "source": booking.source,
            }
        )
    return result


@router.patch("/bookings/{booking_id}/status")
def update_booking_status(
    booking_id: uuid.UUID,
    payload: BookingStatusWrite,
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    booking = db.scalar(
        select(Booking).where(Booking.id == booking_id, Booking.owner_id == owner.id)
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.ends_at > datetime.now(UTC):
        raise HTTPException(status_code=409, detail="Booking has not ended")
    if booking.status not in {BookingStatus.PAID.value, BookingStatus.CHECKED_IN.value}:
        raise HTTPException(status_code=409, detail="Booking status cannot be changed")
    booking.status = payload.status
    db.add(
        AuditLog(
            actor_user_id=owner.id,
            action=f"booking.{payload.status}",
            entity_type="booking",
            entity_id=str(booking.id),
            metadata_json={},
        )
    )
    db.commit()
    return {"booking_id": booking.id, "status": booking.status}


@router.post("/bookings/manual")
def manual_phone_hold(
    payload: ManualHoldCreate,
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    pitch = db.scalar(
        select(Pitch)
        .join(Pitch.venue)
        .where(Pitch.id == payload.pitch_id, Venue.owner_id == owner.id)
    )
    if not pitch:
        raise HTTPException(status_code=404, detail="Pitch not found")
    customer = db.scalar(select(User).where(User.phone == payload.phone))
    if not customer:
        customer = User(
            role=UserRole.CUSTOMER.value,
            display_name=payload.client_name,
            phone=payload.phone,
            preferred_locale="kaa",
        )
        db.add(customer)
        db.flush()
    request = HoldCreate(
        pitch_id=payload.pitch_id,
        date=payload.date,
        hours=payload.hours,
        idempotency_key=f"owner:{owner.id}:{payload.idempotency_key}",
    )
    hold = create_hold(db, customer, request)
    payment_key = f"manual:{owner.id}:{payload.idempotency_key}"
    payment = db.scalar(
        select(Payment).where(
            Payment.user_id == customer.id,
            Payment.idempotency_key == payment_key,
        )
    )
    if not payment:
        payment = Payment(
            user_id=customer.id,
            hold_id=hold.id,
            provider=PaymentProvider.MANUAL.value,
            amount_uzs=hold.total_amount_uzs,
            status=PaymentStatus.PENDING.value,
            idempotency_key=payment_key,
        )
        db.add(payment)
        db.commit()
        db.refresh(payment)
    payment, booking, _qr = confirm_payment(
        db,
        payment_id=payment.id,
        provider_transaction_id=f"owner-phone-{owner.id}-{payload.idempotency_key}",
        amount_uzs=payment.amount_uzs,
        provider_payload={"source": "owner_phone", "recorded_by": str(owner.id)},
    )
    if not booking:
        raise HTTPException(status_code=409, detail="Manual booking conflict")
    booking.source = "owner_phone"
    db.add(
        AuditLog(
            actor_user_id=owner.id,
            action="booking.manual_paid_recorded",
            entity_type="booking",
            entity_id=str(booking.id),
            metadata_json={"payment_id": str(payment.id)},
        )
    )
    db.commit()
    return {"booking_id": booking.id, "status": booking.status, "source": booking.source}


@router.post("/bookings/check-in")
def check_in(
    payload: CheckInRequest,
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    booking = check_in_booking(db, owner, payload.qr_token)
    return {
        "booking_id": booking.id,
        "status": booking.status,
        "checked_in_at": booking.checked_in_at,
    }


@router.post("/bookings/{booking_id}/cancel")
def owner_cancel(
    booking_id: uuid.UUID,
    payload: CancellationRequest,
    owner: User = Depends(require_roles(UserRole.OWNER)),
    db: Session = Depends(get_db),
) -> dict:
    booking, refund = cancel_booking(db, booking_id=booking_id, actor=owner, request=payload)
    return {"status": booking.status, "refund_id": refund.id if refund else None}


@router.get("/finance", response_model=FinancialSummary)
def finance(
    owner: User = Depends(require_roles(UserRole.OWNER)), db: Session = Depends(get_db)
) -> FinancialSummary:
    return owner_summary(db, owner.id)


@router.get("/payouts")
def payout_history(
    owner: User = Depends(require_roles(UserRole.OWNER)), db: Session = Depends(get_db)
) -> list[dict]:
    rows = db.scalars(
        select(Payout).where(Payout.owner_id == owner.id).order_by(Payout.period_end.desc())
    ).all()
    return [
        {
            "id": item.id,
            "period_start": item.period_start,
            "period_end": item.period_end,
            "amount_uzs": item.amount_uzs,
            "status": item.status,
            "paid_at": item.paid_at,
            "reference": item.reference,
        }
        for item in rows
    ]
