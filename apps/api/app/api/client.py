import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db import get_db
from app.deps import current_user, require_roles
from app.enums import UserRole
from app.models import Booking, User
from app.schemas import (
    BookingRead,
    CancellationRequest,
    HoldCreate,
    HoldRead,
    PaymentCheckout,
    PaymentRead,
)
from app.services.booking import create_checkout, create_hold, rotate_qr_token
from app.services.cancellation import cancel_booking

router = APIRouter(prefix="/client", tags=["client"])


@router.post("/holds", response_model=HoldRead)
def hold_slots(
    payload: HoldCreate,
    user: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> HoldRead:
    return HoldRead.model_validate(create_hold(db, user, payload))


@router.post("/payments/checkout", response_model=PaymentRead)
def checkout(
    payload: PaymentCheckout,
    user: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> PaymentRead:
    payment, redirect = create_checkout(db, user, payload)
    return PaymentRead(
        id=payment.id,
        provider=payment.provider,
        status=payment.status,
        amount_uzs=payment.amount_uzs,
        redirect_url=redirect,
        booking_id=payment.booking_id,
    )


@router.get("/bookings", response_model=list[BookingRead])
def my_bookings(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[Booking]:
    return list(
        db.scalars(
            select(Booking)
            .options(joinedload(Booking.pitch))
            .where(Booking.user_id == user.id)
            .order_by(Booking.starts_at.desc())
        ).all()
    )


@router.get("/bookings/{booking_id}", response_model=BookingRead)
def my_booking(
    booking_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Booking:
    booking = db.scalar(
        select(Booking)
        .options(joinedload(Booking.pitch))
        .where(Booking.id == booking_id, Booking.user_id == user.id)
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


@router.post("/bookings/{booking_id}/qr")
def booking_qr(
    booking_id: uuid.UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    booking = db.scalar(select(Booking).where(Booking.id == booking_id, Booking.user_id == user.id))
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    return {"qr_token": rotate_qr_token(db, booking), "single_use": True}


@router.post("/bookings/{booking_id}/cancel")
def cancel_my_booking(
    booking_id: uuid.UUID,
    payload: CancellationRequest,
    user: User = Depends(require_roles(UserRole.CUSTOMER)),
    db: Session = Depends(get_db),
) -> dict:
    booking, refund = cancel_booking(db, booking_id=booking_id, actor=user, request=payload)
    return {
        "booking_id": booking.id,
        "status": booking.status,
        "refund_id": refund.id if refund else None,
        "refund_amount_uzs": refund.amount_uzs if refund else 0,
    }
