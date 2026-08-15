import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Locale = Literal["ru", "kaa"]


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegionRead(ApiModel):
    id: int
    slug: str
    name_ru: str
    name_kaa: str


class PitchRead(ApiModel):
    id: uuid.UUID
    name_ru: str
    name_kaa: str
    capacity: str
    surface: str
    roof: str


class ImageRead(ApiModel):
    id: uuid.UUID
    url: str
    alt_ru: str
    alt_kaa: str


class VenueRead(ApiModel):
    id: uuid.UUID
    slug: str
    name_ru: str
    name_kaa: str
    description_ru: str
    description_kaa: str
    address_ru: str
    address_kaa: str
    latitude: Decimal
    longitude: Decimal
    amenities: list[str]
    region: RegionRead
    pitches: list[PitchRead]
    images: list[ImageRead]


class AvailabilitySlot(ApiModel):
    starts_at: datetime
    ends_at: datetime
    price_uzs: int
    available: bool
    unavailable_reason: str | None = None


class HoldCreate(BaseModel):
    pitch_id: uuid.UUID
    date: date
    hours: list[int] = Field(min_length=1, max_length=8)
    idempotency_key: str = Field(min_length=8, max_length=100)

    @field_validator("hours")
    @classmethod
    def validate_hours(cls, hours: list[int]) -> list[int]:
        unique = sorted(set(hours))
        if len(unique) != len(hours):
            raise ValueError("hours must be unique")
        if any(hour < 0 or hour > 23 for hour in unique):
            raise ValueError("hours must be in range 0..23")
        if unique != list(range(unique[0], unique[-1] + 1)):
            raise ValueError("hours must be consecutive")
        return unique


class HoldRead(ApiModel):
    id: uuid.UUID
    status: str
    expires_at: datetime
    total_amount_uzs: int


class PaymentCheckout(BaseModel):
    hold_id: uuid.UUID
    provider: Literal["sandbox", "payme", "click"]
    idempotency_key: str = Field(min_length=8, max_length=100)


class PaymentRead(ApiModel):
    id: uuid.UUID
    provider: str
    status: str
    amount_uzs: int
    redirect_url: str | None = None
    booking_id: uuid.UUID | None = None


class BookingRead(ApiModel):
    id: uuid.UUID
    status: str
    public_code: str
    starts_at: datetime
    ends_at: datetime
    gross_amount_uzs: int
    owner_net_uzs: int
    pitch: PitchRead


class TelegramSessionCreate(BaseModel):
    locale: Locale = "kaa"


class TelegramSessionRead(BaseModel):
    session_token: str
    bot_url: str
    expires_at: datetime


class TelegramVerify(BaseModel):
    session_token: str
    code: str = Field(pattern=r"^\d{6}$")


class TokenRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserRead"


class UserRead(ApiModel):
    id: uuid.UUID
    role: str
    display_name: str
    avatar_url: str | None
    phone: str | None
    preferred_locale: str


class OwnerGoogleLogin(BaseModel):
    credential: str


class AdminMfaVerify(BaseModel):
    mfa_token: str
    code: str = Field(pattern=r"^\d{6}$")


class DevLogin(BaseModel):
    role: Literal["customer", "owner", "admin"]


class VenueCreate(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=180)
    region_id: int
    name_ru: str = Field(min_length=2, max_length=200)
    name_kaa: str = Field(min_length=2, max_length=200)
    description_ru: str = ""
    description_kaa: str = ""
    address_ru: str = Field(min_length=4, max_length=300)
    address_kaa: str = Field(min_length=4, max_length=300)
    latitude: Decimal = Field(ge=-90, le=90)
    longitude: Decimal = Field(ge=-180, le=180)
    phone: str = Field(pattern=r"^\+998\d{9}$")
    amenities: list[str] = []


class PitchCreate(BaseModel):
    name_ru: str = Field(min_length=2, max_length=160)
    name_kaa: str = Field(min_length=2, max_length=160)
    capacity: Literal["5x5", "6x6", "7x7", "8x8", "9x9", "10x10", "11x11"]
    surface: Literal["artificial", "grass"]
    roof: Literal["open", "covered"]


class ScheduleSlotWrite(BaseModel):
    day_of_week: int = Field(ge=0, le=6)
    start_hour: int = Field(ge=0, le=23)
    price_uzs: int = Field(ge=0)
    is_available: bool = True


class ScheduleOverrideWrite(BaseModel):
    start_hour: int = Field(ge=0, le=23)
    is_available: bool
    price_uzs: int | None = Field(default=None, ge=0)
    reason: str | None = Field(default=None, max_length=300)


class BookingStatusWrite(BaseModel):
    status: Literal["completed", "no_show"]


class ModerationDecision(BaseModel):
    decision: Literal["publish", "request_changes", "suspend"]
    note: str | None = Field(default=None, max_length=2000)


class OwnerInvite(BaseModel):
    email: str
    platform_fee_percent: Decimal = Field(default=Decimal("10.00"), ge=0, le=100)
    provider_fee_payer: Literal["platform", "owner", "customer"] = "owner"
    payout_period_days: int = Field(default=7, ge=1, le=31)


class OwnerFinancialSettings(BaseModel):
    platform_fee_percent: Decimal = Field(ge=0, le=100)
    provider_fee_payer: Literal["platform", "owner", "customer"]
    payout_period_days: int = Field(ge=1, le=31)
    refund_after_payout_policy: Literal["negative_balance", "reserve_deduction"]
    cancellation_policy: dict[str, dict[str, int | bool]]


class CancellationRequest(BaseModel):
    reason: Literal[
        "customer_early",
        "customer_late",
        "customer_reschedule",
        "weather",
        "technical",
        "owner",
        "platform",
        "no_show",
    ]
    idempotency_key: str = Field(min_length=8, max_length=100)


class ManualHoldCreate(BaseModel):
    pitch_id: uuid.UUID
    client_name: str = Field(min_length=2, max_length=160)
    phone: str = Field(pattern=r"^\+998\d{9}$")
    date: date
    hours: list[int] = Field(min_length=1, max_length=8)
    idempotency_key: str = Field(min_length=8, max_length=100)


class CheckInRequest(BaseModel):
    qr_token: str = Field(min_length=32, max_length=200)


class FinancialSummary(BaseModel):
    gross_uzs: int
    platform_fee_uzs: int
    provider_fee_uzs: int
    refunds_uzs: int
    owner_balance_uzs: int


class PayoutGenerate(BaseModel):
    owner_id: uuid.UUID
    period_start: date
    period_end: date


class PayoutMarkPaid(BaseModel):
    reference: str = Field(min_length=3, max_length=255)


TokenRead.model_rebuild()
