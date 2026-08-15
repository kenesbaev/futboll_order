from enum import StrEnum


class UserRole(StrEnum):
    CUSTOMER = "customer"
    OWNER = "owner"
    ADMIN = "admin"


class ModerationStatus(StrEnum):
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    CHANGES_REQUESTED = "changes_requested"
    PUBLISHED = "published"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"


class BookingStatus(StrEnum):
    HELD = "held"
    PAYMENT_PENDING = "payment_pending"
    PAID = "paid"
    CHECKED_IN = "checked_in"
    COMPLETED = "completed"
    NO_SHOW = "no_show"
    CANCELLED_NO_REFUND = "cancelled_no_refund"
    REFUND_PENDING = "refund_pending"
    REFUNDED = "refunded"
    EXPIRED = "expired"


class PaymentStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    CANCELLED = "cancelled"
    FAILED = "failed"
    REFUNDED = "refunded"
    CONFLICT_REFUND_PENDING = "conflict_refund_pending"


class PaymentProvider(StrEnum):
    SANDBOX = "sandbox"
    PAYME = "payme"
    CLICK = "click"
    MANUAL = "manual"


class FeePayer(StrEnum):
    PLATFORM = "platform"
    OWNER = "owner"
    CUSTOMER = "customer"


class CancellationReason(StrEnum):
    CUSTOMER_EARLY = "customer_early"
    CUSTOMER_LATE = "customer_late"
    CUSTOMER_RESCHEDULE = "customer_reschedule"
    WEATHER = "weather"
    TECHNICAL = "technical"
    OWNER = "owner"
    PLATFORM = "platform"
    NO_SHOW = "no_show"


class LedgerEntryType(StrEnum):
    BOOKING_GROSS = "booking_gross"
    PLATFORM_COMMISSION = "platform_commission"
    PROVIDER_FEE = "provider_fee"
    REFUND = "refund"
    PAYOUT = "payout"
    ADJUSTMENT = "adjustment"


class OutboxStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    SENT = "sent"
    FAILED = "failed"
