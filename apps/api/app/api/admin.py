import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.deps import require_roles
from app.enums import LedgerEntryType, ModerationStatus, PaymentStatus, UserRole
from app.models import (
    AuditLog,
    Booking,
    CommissionLedger,
    OwnerAccess,
    Payment,
    PaymentCallbackEvent,
    Payout,
    User,
    Venue,
)
from app.schemas import (
    ModerationDecision,
    OwnerFinancialSettings,
    OwnerInvite,
    PayoutGenerate,
    PayoutMarkPaid,
)
from app.services.cancellation import complete_refund
from app.services.finance import owner_summary

router = APIRouter(prefix="/admin", tags=["admin"])
settings = get_settings()


@router.post("/owners/invite")
def invite_owner(
    payload: OwnerInvite,
    admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    email = payload.email.strip().lower()
    access = db.scalar(select(OwnerAccess).where(OwnerAccess.email == email))
    if access:
        access.platform_fee_percent = payload.platform_fee_percent
        access.provider_fee_payer = payload.provider_fee_payer
        access.payout_period_days = payload.payout_period_days
        access.is_active = True
    else:
        access = OwnerAccess(
            email=email,
            invited_by_id=admin.id,
            platform_fee_percent=payload.platform_fee_percent,
            provider_fee_payer=payload.provider_fee_payer,
            payout_period_days=payload.payout_period_days,
        )
        db.add(access)
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="owner_access.upsert",
            entity_type="owner_access",
            entity_id=str(access.id),
            metadata_json={"email": email},
        )
    )
    db.commit()
    return {"id": access.id, "email": access.email, "is_active": access.is_active}


@router.put("/owners/{owner_id}/financial-settings")
def update_owner_financial_settings(
    owner_id: uuid.UUID,
    payload: OwnerFinancialSettings,
    admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    access = db.scalar(select(OwnerAccess).where(OwnerAccess.owner_user_id == owner_id))
    if not access:
        raise HTTPException(status_code=404, detail="Owner financial settings not found")
    for key, value in payload.model_dump().items():
        setattr(access, key, value)
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="owner_financial_settings.updated",
            entity_type="owner_access",
            entity_id=str(access.id),
            metadata_json={
                "platform_fee_percent": str(payload.platform_fee_percent),
                "provider_fee_payer": payload.provider_fee_payer,
                "payout_period_days": payload.payout_period_days,
                "refund_after_payout_policy": payload.refund_after_payout_policy,
            },
        )
    )
    db.commit()
    return {"id": access.id, **payload.model_dump(mode="json")}


@router.get("/venues/pending")
def pending_venues(
    _admin: User = Depends(require_roles(UserRole.ADMIN)), db: Session = Depends(get_db)
) -> list[dict]:
    venues = db.scalars(
        select(Venue)
        .where(Venue.status == ModerationStatus.PENDING_REVIEW.value)
        .order_by(Venue.updated_at)
    ).all()
    return [
        {
            "id": item.id,
            "name_ru": item.name_ru,
            "name_kaa": item.name_kaa,
            "owner_id": item.owner_id,
            "address_ru": item.address_ru,
            "status": item.status,
        }
        for item in venues
    ]


@router.post("/venues/{venue_id}/moderate")
def moderate_venue(
    venue_id: uuid.UUID,
    payload: ModerationDecision,
    admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    venue = db.get(Venue, venue_id)
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")
    status_map = {
        "publish": ModerationStatus.PUBLISHED.value,
        "request_changes": ModerationStatus.CHANGES_REQUESTED.value,
        "suspend": ModerationStatus.SUSPENDED.value,
    }
    venue.status = status_map[payload.decision]
    venue.moderation_note = payload.note
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action=f"venue.{payload.decision}",
            entity_type="venue",
            entity_id=str(venue.id),
            metadata_json={"note": payload.note},
        )
    )
    db.commit()
    return {"id": venue.id, "status": venue.status}


@router.get("/dashboard")
def dashboard(
    _admin: User = Depends(require_roles(UserRole.ADMIN)), db: Session = Depends(get_db)
) -> dict:
    return {
        "published_venues": db.scalar(
            select(func.count())
            .select_from(Venue)
            .where(Venue.status == ModerationStatus.PUBLISHED.value)
        ),
        "pending_venues": db.scalar(
            select(func.count())
            .select_from(Venue)
            .where(Venue.status == ModerationStatus.PENDING_REVIEW.value)
        ),
        "bookings": db.scalar(select(func.count()).select_from(Booking)),
        "gross_uzs": int(
            db.scalar(select(func.coalesce(func.sum(Booking.gross_amount_uzs), 0))) or 0
        ),
        "stuck_payments": db.scalar(
            select(func.count())
            .select_from(Payment)
            .where(
                Payment.status == PaymentStatus.PENDING.value,
                Payment.created_at < datetime.now(UTC) - timedelta(minutes=15),
            )
        ),
    }


@router.post("/payouts")
def generate_payout(
    payload: PayoutGenerate,
    admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    if payload.period_end < payload.period_start:
        raise HTTPException(status_code=422, detail="Invalid payout period")
    owner = db.scalar(
        select(User).where(User.id == payload.owner_id, User.role == UserRole.OWNER.value)
    )
    if not owner:
        raise HTTPException(status_code=404, detail="Owner not found")
    existing = db.scalar(
        select(Payout).where(
            Payout.owner_id == owner.id,
            Payout.period_start == payload.period_start,
            Payout.period_end == payload.period_end,
        )
    )
    if existing:
        return {"id": existing.id, "amount_uzs": existing.amount_uzs, "status": existing.status}
    balance = owner_summary(db, owner.id).owner_balance_uzs
    if balance <= 0:
        raise HTTPException(status_code=409, detail="Owner has no positive balance")
    payout = Payout(
        owner_id=owner.id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        amount_uzs=balance,
        opening_balance_uzs=balance,
        closing_balance_uzs=0,
        status="draft",
    )
    db.add(payout)
    db.flush()
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="payout.generated",
            entity_type="payout",
            entity_id=str(payout.id),
            metadata_json={"amount_uzs": balance},
        )
    )
    db.commit()
    return {"id": payout.id, "amount_uzs": payout.amount_uzs, "status": payout.status}


@router.get("/payouts")
def payout_registry(
    _admin: User = Depends(require_roles(UserRole.ADMIN)), db: Session = Depends(get_db)
) -> list[dict]:
    rows = db.scalars(select(Payout).order_by(Payout.period_end.desc())).all()
    return [
        {
            "id": item.id,
            "owner_id": item.owner_id,
            "period_start": item.period_start,
            "period_end": item.period_end,
            "amount_uzs": item.amount_uzs,
            "status": item.status,
            "paid_at": item.paid_at,
            "reference": item.reference,
        }
        for item in rows
    ]


@router.post("/payouts/{payout_id}/mark-paid")
def mark_payout_paid(
    payout_id: uuid.UUID,
    payload: PayoutMarkPaid,
    admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    payout = db.scalar(select(Payout).where(Payout.id == payout_id).with_for_update())
    if not payout:
        raise HTTPException(status_code=404, detail="Payout not found")
    if payout.status == "paid":
        return {"id": payout.id, "status": payout.status, "reference": payout.reference}
    payout.status = "paid"
    payout.paid_at = datetime.now(UTC)
    payout.reference = payload.reference
    db.add(
        CommissionLedger(
            owner_id=payout.owner_id,
            payout_id=payout.id,
            entry_type=LedgerEntryType.PAYOUT.value,
            amount_uzs=payout.amount_uzs,
            balance_effect_uzs=-payout.amount_uzs,
            details={"reference": payload.reference},
        )
    )
    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="payout.marked_paid",
            entity_type="payout",
            entity_id=str(payout.id),
            metadata_json={"reference": payload.reference},
        )
    )
    db.commit()
    return {"id": payout.id, "status": payout.status, "reference": payout.reference}


@router.get("/payments/events")
def callback_events(
    _admin: User = Depends(require_roles(UserRole.ADMIN)), db: Session = Depends(get_db)
) -> list[dict]:
    events = db.scalars(
        select(PaymentCallbackEvent).order_by(PaymentCallbackEvent.created_at.desc()).limit(100)
    ).all()
    return [
        {
            "id": event.id,
            "provider": event.provider,
            "key": event.external_event_key,
            "status": event.status,
            "created_at": event.created_at,
        }
        for event in events
    ]


@router.post("/refunds/{refund_id}/sandbox-complete")
def sandbox_complete_refund(
    refund_id: uuid.UUID,
    _admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict:
    if settings.is_production:
        raise HTTPException(status_code=404, detail="Not found")
    refund = complete_refund(db, refund_id=refund_id, provider_refund_id=f"sandbox-{refund_id}")
    return {"id": refund.id, "status": refund.status}
