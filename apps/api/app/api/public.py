import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.enums import ModerationStatus
from app.models import Pitch, Region, Venue
from app.schemas import AvailabilitySlot, RegionRead, VenueRead
from app.services.booking import get_availability

router = APIRouter(prefix="/public", tags=["public"])
settings = get_settings()


@router.get("/config")
def public_config() -> dict:
    providers: list[str] = []
    if not settings.is_production:
        providers.append("sandbox")
    if settings.click_enabled:
        providers.append("click")
    if settings.payme_enabled:
        providers.append("payme")
    return {"locales": ["ru", "kaa"], "payment_providers": providers}


@router.get("/regions", response_model=list[RegionRead])
def regions(db: Session = Depends(get_db)) -> list[Region]:
    return list(
        db.scalars(select(Region).where(Region.is_active.is_(True)).order_by(Region.id)).all()
    )


@router.get("/venues", response_model=list[VenueRead])
def venues(
    region: str | None = None,
    capacity: str | None = None,
    surface: str | None = None,
    roof: str | None = None,
    search: str | None = None,
    db: Session = Depends(get_db),
) -> list[Venue]:
    query = (
        select(Venue)
        .options(
            selectinload(Venue.region),
            selectinload(Venue.pitches),
            selectinload(Venue.images),
        )
        .join(Venue.region)
        .where(Venue.status == ModerationStatus.PUBLISHED.value)
    )
    if region:
        query = query.where(Region.slug == region)
    if any((capacity, surface, roof)):
        query = query.join(Venue.pitches)
        if capacity:
            query = query.where(Pitch.capacity == capacity)
        if surface:
            query = query.where(Pitch.surface == surface)
        if roof:
            query = query.where(Pitch.roof == roof)
    if search:
        pattern = f"%{search}%"
        query = query.where(
            Venue.name_ru.ilike(pattern)
            | Venue.name_kaa.ilike(pattern)
            | Venue.address_ru.ilike(pattern)
            | Venue.address_kaa.ilike(pattern)
        )
    # SQL DISTINCT cannot compare PostgreSQL JSON columns (amenities). ORM-level
    # unique() safely removes venue duplicates introduced by pitch filters.
    return list(db.scalars(query.order_by(Venue.created_at.desc())).unique().all())


@router.get("/venues/{slug}", response_model=VenueRead)
def venue_detail(slug: str, db: Session = Depends(get_db)) -> Venue:
    from fastapi import HTTPException

    venue = db.scalar(
        select(Venue)
        .options(
            selectinload(Venue.region),
            selectinload(Venue.pitches),
            selectinload(Venue.images),
        )
        .where(Venue.slug == slug, Venue.status == ModerationStatus.PUBLISHED.value)
    )
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")
    return venue


@router.get("/pitches/{pitch_id}/availability", response_model=list[AvailabilitySlot])
def availability(
    pitch_id: uuid.UUID,
    day: date = Query(alias="date"),
    db: Session = Depends(get_db),
) -> list[AvailabilitySlot]:
    return get_availability(db, pitch_id, day)
