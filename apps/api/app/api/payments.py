import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.enums import PaymentProvider, PaymentStatus
from app.models import Payment, PaymentCallbackEvent, User
from app.schemas import CancellationRequest
from app.security import secure_equals
from app.services.booking import confirm_payment
from app.services.cancellation import cancel_booking, complete_refund

router = APIRouter(prefix="/payments", tags=["payments"])
settings = get_settings()


def _record_event(
    db: Session,
    *,
    provider: str,
    key: str,
    request_payload: dict,
    response_payload: dict,
    status: str,
) -> None:
    existing = db.scalar(
        select(PaymentCallbackEvent).where(
            PaymentCallbackEvent.provider == provider,
            PaymentCallbackEvent.external_event_key == key,
        )
    )
    if not existing:
        db.add(
            PaymentCallbackEvent(
                provider=provider,
                external_event_key=key,
                request_payload=request_payload,
                response_payload=response_payload,
                status=status,
            )
        )


@router.post("/sandbox/{payment_id}/complete")
def sandbox_complete(payment_id: uuid.UUID, db: Session = Depends(get_db)) -> dict:
    if settings.is_production:
        raise HTTPException(status_code=404, detail="Not found")
    payment = db.get(Payment, payment_id)
    if not payment or payment.provider != PaymentProvider.SANDBOX.value:
        raise HTTPException(status_code=404, detail="Sandbox payment not found")
    payment, booking, qr_token = confirm_payment(
        db,
        payment_id=payment.id,
        provider_transaction_id=f"sandbox-{payment.id}",
        amount_uzs=payment.amount_uzs,
        provider_payload={"mode": "sandbox"},
    )
    return {
        "payment_id": payment.id,
        "status": payment.status,
        "booking_id": booking.id if booking else None,
        "qr_token": qr_token,
    }


def _payme_error(request_id: object, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}
    )


@router.post("/payme")
async def payme_rpc(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> JSONResponse:
    if not settings.payme_enabled:
        raise HTTPException(status_code=503, detail="Payme is disabled")
    import base64

    expected = base64.b64encode(f"{settings.payme_login}:{settings.payme_key}".encode()).decode()
    if not authorization or not secure_equals(authorization, f"Basic {expected}"):
        return _payme_error(None, -32504, "Insufficient privilege")
    body = await request.json()
    request_id = body.get("id")
    method = body.get("method")
    params = body.get("params") or {}
    provider_tx = str(params.get("id") or "")
    account = params.get("account") or {}
    payment_id_value = account.get("order_id") or params.get("transaction")
    payment = None
    if payment_id_value:
        try:
            payment = db.get(Payment, uuid.UUID(str(payment_id_value)))
        except ValueError:
            payment = None
    if not payment and provider_tx:
        payment = db.scalar(
            select(Payment).where(
                Payment.provider == PaymentProvider.PAYME.value,
                Payment.provider_transaction_id == provider_tx,
            )
        )
    if not payment or payment.provider != PaymentProvider.PAYME.value:
        return _payme_error(request_id, -31050, "Order not found")
    amount_tiyin = int(params.get("amount") or payment.amount_uzs * 100)
    if amount_tiyin != payment.amount_uzs * 100:
        return _payme_error(request_id, -31001, "Incorrect amount")

    now_ms = int(datetime.now(UTC).timestamp() * 1000)
    if method == "CheckPerformTransaction":
        result = {"allow": payment.status == PaymentStatus.PENDING.value}
    elif method == "CreateTransaction":
        if payment.provider_transaction_id and payment.provider_transaction_id != provider_tx:
            return _payme_error(request_id, -31008, "Order already has a transaction")
        payment.provider_transaction_id = provider_tx
        create_time = int(payment.provider_payload.get("create_time") or now_ms)
        payment.provider_payload = {**payment.provider_payload, "create_time": create_time}
        result = {"create_time": create_time, "transaction": str(payment.id), "state": 1}
    elif method == "PerformTransaction":
        try:
            payment, booking, _qr = confirm_payment(
                db,
                payment_id=payment.id,
                provider_transaction_id=provider_tx,
                amount_uzs=payment.amount_uzs,
                provider_payload={**payment.provider_payload, "perform_time": now_ms},
            )
        except HTTPException as exc:
            return _payme_error(request_id, -31008, str(exc.detail))
        result = {
            "transaction": str(payment.id),
            "perform_time": now_ms,
            "state": 2 if booking else -2,
        }
    elif method == "CheckTransaction":
        state = (
            2
            if payment.status == PaymentStatus.SUCCEEDED.value
            else -2
            if payment.status
            in {
                PaymentStatus.CANCELLED.value,
                PaymentStatus.REFUNDED.value,
            }
            else 1
        )
        result = {
            "create_time": int(payment.created_at.timestamp() * 1000),
            "perform_time": int(payment.performed_at.timestamp() * 1000)
            if payment.performed_at
            else 0,
            "cancel_time": int(payment.cancelled_at.timestamp() * 1000)
            if payment.cancelled_at
            else 0,
            "transaction": str(payment.id),
            "state": state,
            "reason": None,
        }
    elif method == "CancelTransaction":
        if payment.booking_id and payment.status == PaymentStatus.SUCCEEDED.value:
            customer = db.get(User, payment.user_id)
            if not customer:
                return _payme_error(request_id, -31008, "Customer not found")
            _booking, refund = cancel_booking(
                db,
                booking_id=payment.booking_id,
                actor=customer,
                request=CancellationRequest(
                    reason="platform",
                    idempotency_key=f"payme-cancel-{provider_tx}",
                ),
            )
            if refund:
                complete_refund(
                    db,
                    refund_id=refund.id,
                    provider_refund_id=f"payme-{provider_tx}",
                )
        else:
            payment.status = PaymentStatus.CANCELLED.value
            payment.cancelled_at = datetime.now(UTC)
        result = {"transaction": str(payment.id), "cancel_time": now_ms, "state": -2}
    else:
        return _payme_error(request_id, -32601, "Method not found")

    response = {"jsonrpc": "2.0", "id": request_id, "result": result}
    _record_event(
        db,
        provider="payme",
        key=f"{provider_tx}:{method}",
        request_payload=body,
        response_payload=response,
        status="processed",
    )
    db.commit()
    return JSONResponse(response)


def _click_sign(parts: list[object]) -> str:
    return hashlib.md5("".join(str(part) for part in parts).encode()).hexdigest()  # noqa: S324


@router.post("/click/prepare")
def click_prepare(
    click_trans_id: str = Form(),
    service_id: str = Form(),
    click_paydoc_id: str = Form(),
    merchant_trans_id: str = Form(),
    amount: str = Form(),
    action: str = Form(),
    sign_time: str = Form(),
    sign_string: str = Form(),
    db: Session = Depends(get_db),
) -> dict:
    if not settings.click_enabled:
        raise HTTPException(status_code=503, detail="CLICK is disabled")
    expected = _click_sign(
        [
            click_trans_id,
            service_id,
            settings.click_secret_key,
            merchant_trans_id,
            amount,
            action,
            sign_time,
        ]
    )
    if not secure_equals(sign_string.lower(), expected.lower()):
        return {"error": -1, "error_note": "SIGN CHECK FAILED!"}
    try:
        payment = db.get(Payment, uuid.UUID(merchant_trans_id))
    except ValueError:
        payment = None
    if not payment or payment.provider != PaymentProvider.CLICK.value:
        return {"error": -5, "error_note": "User does not exist"}
    if Decimal(amount) != Decimal(payment.amount_uzs):
        return {"error": -2, "error_note": "Incorrect parameter amount"}
    response = {
        "click_trans_id": click_trans_id,
        "merchant_trans_id": merchant_trans_id,
        "merchant_prepare_id": str(payment.id),
        "error": 0,
        "error_note": "Success",
    }
    payment.provider_transaction_id = click_trans_id
    _record_event(
        db,
        provider="click",
        key=f"{click_trans_id}:prepare",
        request_payload={"click_paydoc_id": click_paydoc_id, "amount": amount},
        response_payload=response,
        status="processed",
    )
    db.commit()
    return response


@router.post("/click/complete")
def click_complete(
    click_trans_id: str = Form(),
    service_id: str = Form(),
    click_paydoc_id: str = Form(),
    merchant_trans_id: str = Form(),
    merchant_prepare_id: str = Form(),
    amount: str = Form(),
    action: str = Form(),
    error: str = Form(),
    error_note: str = Form(),
    sign_time: str = Form(),
    sign_string: str = Form(),
    db: Session = Depends(get_db),
) -> dict:
    if not settings.click_enabled:
        raise HTTPException(status_code=503, detail="CLICK is disabled")
    expected = _click_sign(
        [
            click_trans_id,
            service_id,
            settings.click_secret_key,
            merchant_trans_id,
            merchant_prepare_id,
            amount,
            action,
            sign_time,
        ]
    )
    if not secure_equals(sign_string.lower(), expected.lower()):
        return {"error": -1, "error_note": "SIGN CHECK FAILED!"}
    try:
        payment_id = uuid.UUID(merchant_prepare_id)
    except ValueError:
        return {"error": -6, "error_note": "Transaction does not exist"}
    payment = db.get(Payment, payment_id)
    if not payment:
        return {"error": -6, "error_note": "Transaction does not exist"}
    if int(error) < 0:
        payment.status = PaymentStatus.FAILED.value
        db.commit()
        return {"error": -9, "error_note": error_note}
    try:
        payment, booking, _qr = confirm_payment(
            db,
            payment_id=payment.id,
            provider_transaction_id=click_trans_id,
            amount_uzs=int(Decimal(amount)),
            provider_payload={"click_paydoc_id": click_paydoc_id},
        )
    except HTTPException as exc:
        return {"error": -9, "error_note": str(exc.detail)}
    response = {
        "click_trans_id": click_trans_id,
        "merchant_trans_id": merchant_trans_id,
        "merchant_confirm_id": str(booking.id) if booking else str(payment.id),
        "error": 0,
        "error_note": "Success",
    }
    _record_event(
        db,
        provider="click",
        key=f"{click_trans_id}:complete",
        request_payload={"amount": amount, "action": action},
        response_payload=response,
        status="processed",
    )
    db.commit()
    return response
