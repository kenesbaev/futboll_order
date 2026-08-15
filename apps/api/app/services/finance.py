import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.enums import LedgerEntryType
from app.models import Booking, CommissionLedger
from app.schemas import FinancialSummary


def owner_summary(db: Session, owner_id: uuid.UUID) -> FinancialSummary:
    gross = db.scalar(
        select(func.coalesce(func.sum(Booking.gross_amount_uzs), 0)).where(
            Booking.owner_id == owner_id
        )
    )
    platform_fee = db.scalar(
        select(func.coalesce(func.sum(Booking.platform_fee_uzs), 0)).where(
            Booking.owner_id == owner_id
        )
    )
    provider_fee = db.scalar(
        select(func.coalesce(func.sum(Booking.provider_fee_uzs), 0)).where(
            Booking.owner_id == owner_id
        )
    )
    refunds = db.scalar(
        select(func.coalesce(func.sum(CommissionLedger.amount_uzs), 0)).where(
            CommissionLedger.owner_id == owner_id,
            CommissionLedger.entry_type == LedgerEntryType.REFUND.value,
        )
    )
    balance = db.scalar(
        select(func.coalesce(func.sum(CommissionLedger.balance_effect_uzs), 0)).where(
            CommissionLedger.owner_id == owner_id
        )
    )
    return FinancialSummary(
        gross_uzs=int(gross or 0),
        platform_fee_uzs=int(platform_fee or 0),
        provider_fee_uzs=int(provider_fee or 0),
        refunds_uzs=int(refunds or 0),
        owner_balance_uzs=int(balance or 0),
    )
