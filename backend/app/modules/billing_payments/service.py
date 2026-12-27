from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.core.money import ZERO, to_decimal
from app.core.realtime import get_event_publisher
from app.db.models import (
    Bill,
    CafeTable,
    Order,
    OrderItemStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    WebhookEvent,
)
from app.modules.audit.service import record_audit_log
from app.modules.billing_payments.providers import get_payment_provider
from app.modules.orders.service import format_order_number
from app.modules.settings.service import get_or_create_settings


class RecordPaymentIn(BaseModel):
    method: PaymentMethod = PaymentMethod.CASH
    amount: Decimal = Field(gt=Decimal("0.00"), le=Decimal("999999.99"))
    idempotency_key: str = Field(min_length=8, max_length=128)
    reference_code: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=300)


class CreateGatewayOrderIn(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)


class RefundIn(BaseModel):
    amount: Decimal = Field(gt=Decimal("0.00"), le=Decimal("999999.99"))
    reason: str = Field(min_length=3, max_length=300)


def _recalculate_bill_payment_state(db: Session, bill: Bill) -> None:
    payments = db.query(Payment).filter(Payment.bill_id == bill.id).all()
    paid_sum = sum(
        (to_decimal(p.amount) for p in payments if p.status == PaymentStatus.PAID),
        ZERO,
    )
    refunded_sum = sum(
        (to_decimal(p.amount) for p in payments if p.status == PaymentStatus.REFUNDED),
        ZERO,
    )
    net_paid = max(ZERO, paid_sum - refunded_sum)
    total = to_decimal(bill.total_amount)
    bill.paid_amount = net_paid
    bill.balance_due = max(ZERO, total - net_paid)

    if total > ZERO and net_paid >= total:
        bill.payment_status = PaymentStatus.PAID
    elif net_paid > ZERO:
        bill.payment_status = PaymentStatus.PARTIALLY_PAID
    elif refunded_sum > ZERO and paid_sum == ZERO:
        bill.payment_status = PaymentStatus.REFUNDED
    elif any(p.status == PaymentStatus.PENDING for p in payments):
        bill.payment_status = PaymentStatus.PENDING
    elif any(p.status == PaymentStatus.FAILED for p in payments):
        bill.payment_status = PaymentStatus.FAILED
    else:
        bill.payment_status = PaymentStatus.UNPAID


def record_staff_payment(
    db: Session,
    bill_id: str,
    payload: RecordPaymentIn,
    *,
    actor_id: str,
    actor_role: str,
) -> dict:
    if payload.method != PaymentMethod.CASH:
        raise AppError(
            400,
            "PAYMENT_METHOD_DISABLED",
            "Only Cash payments are accepted at this cafe.",
        )

    existing = db.query(Payment).filter(Payment.idempotency_key == payload.idempotency_key).first()
    if existing:
        bill = db.query(Bill).filter(Bill.id == existing.bill_id).first()
        return {
            "payment_id": existing.id,
            "bill_id": existing.bill_id,
            "status": existing.status.value,
            "bill_payment_status": bill.payment_status.value if bill else "",
            "paid_amount": str(bill.paid_amount) if bill else "0.00",
            "balance_due": str(bill.balance_due) if bill else "0.00",
        }

    bill = db.query(Bill).filter(Bill.id == bill_id).with_for_update().first()
    if not bill:
        raise AppError(404, "BILL_NOT_FOUND", "Bill not found.")

    amount = to_decimal(payload.amount)
    if amount > to_decimal(bill.balance_due):
        raise AppError(
            400,
            "OVERPAYMENT_REJECTED",
            f"Payment amount (₹{amount}) exceeds remaining balance due (₹{bill.balance_due}).",
        )

    now = datetime.now(timezone.utc)
    payment = Payment(
        bill_id=bill.id,
        method=payload.method,
        status=PaymentStatus.PAID,
        amount=amount,
        provider="MANUAL",
        reference_code=payload.reference_code.strip() if payload.reference_code else None,
        idempotency_key=payload.idempotency_key,
        recorded_by_id=actor_id,
        verified_at=now,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(payment)
    db.flush()

    old_status = bill.payment_status.value
    _recalculate_bill_payment_state(db, bill)
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="PAYMENT_CONFIRMED",
        entity_type="bills",
        entity_id=bill.id,
        old_values={"payment_status": old_status},
        new_values={
            "payment_id": payment.id,
            "method": payment.method.value,
            "amount": str(amount),
            "bill_payment_status": bill.payment_status.value,
        },
    )
    db.commit()

    get_event_publisher().publish(
        channels=["manager", "owner"],
        event_type="payment.updated",
        payload={"bill_id": bill.id, "payment_status": bill.payment_status.value},
    )
    return {
        "payment_id": payment.id,
        "bill_id": bill.id,
        "status": payment.status.value,
        "bill_payment_status": bill.payment_status.value,
        "paid_amount": str(bill.paid_amount),
        "balance_due": str(bill.balance_due),
    }


def create_gateway_payment_order(
    db: Session,
    bill_id: str,
    payload: CreateGatewayOrderIn,
) -> dict:
    """Create a Razorpay/mock order. Keeps payment PENDING — NEVER marks PAID."""
    existing = db.query(Payment).filter(Payment.idempotency_key == payload.idempotency_key).first()
    if existing:
        return {
            "payment_id": existing.id,
            "provider": existing.provider,
            "provider_order_id": existing.provider_order_id,
            "amount": str(existing.amount),
            "status": existing.status.value,
        }

    bill = db.query(Bill).filter(Bill.id == bill_id).with_for_update().first()
    if not bill:
        raise AppError(404, "BILL_NOT_FOUND", "Bill not found.")
    due = to_decimal(bill.balance_due)
    if due <= ZERO:
        raise AppError(409, "BILL_ALREADY_PAID", "Bill has no remaining balance due.")

    settings = get_or_create_settings(db)
    provider = get_payment_provider()
    gw_order = provider.create_order(amount=due, currency=settings.currency, receipt=bill.bill_number)

    payment = Payment(
        bill_id=bill.id,
        method=PaymentMethod.UPI_QR,
        status=PaymentStatus.PENDING,
        amount=due,
        provider=gw_order.provider,
        provider_order_id=gw_order.provider_order_id,
        idempotency_key=payload.idempotency_key,
    )
    db.add(payment)
    db.flush()
    _recalculate_bill_payment_state(db, bill)
    db.commit()

    return {
        "payment_id": payment.id,
        "provider": gw_order.provider,
        "provider_order_id": gw_order.provider_order_id,
        "amount_paise": gw_order.amount_paise,
        "amount": str(due),
        "currency": gw_order.currency,
        "key_id": gw_order.key_id,
        "status": PaymentStatus.PENDING.value,
    }


def process_razorpay_webhook(
    db: Session,
    raw_body: bytes,
    signature: str,
) -> dict:
    """
    Verify raw-body HMAC signature, deduplicate via `webhook_events`,
    and atomically confirm or fail matching payments.
    """
    provider = get_payment_provider()
    sig_valid = provider.verify_webhook_signature(raw_body, signature)
    if not sig_valid:
        raise AppError(400, "INVALID_SIGNATURE", "Webhook signature verification failed.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise AppError(400, "INVALID_JSON", "Webhook body must be valid JSON.") from exc

    event_id = str(payload.get("id") or payload.get("event_id") or "")
    event_type = str(payload.get("event") or "")
    if not event_id or not event_type:
        raise AppError(400, "MISSING_EVENT_FIELDS", "Webhook payload missing event id or type.")

    webhook = WebhookEvent(
        provider="RAZORPAY",
        event_id=event_id,
        event_type=event_type,
        signature_valid=True,
        payload_json=payload,
    )
    db.add(webhook)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"ok": True, "duplicate": True, "event_id": event_id}

    entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    provider_order_id = entity.get("order_id")
    provider_payment_id = entity.get("id")

    if provider_order_id:
        payment = (
            db.query(Payment)
            .filter(Payment.provider_order_id == provider_order_id)
            .with_for_update()
            .first()
        )
        if payment:
            bill = db.query(Bill).filter(Bill.id == payment.bill_id).with_for_update().first()
            if event_type == "payment.captured" and payment.status != PaymentStatus.PAID:
                payment.status = PaymentStatus.PAID
                payment.provider_payment_id = provider_payment_id
                payment.verified_at = datetime.now(timezone.utc)
                if bill:
                    _recalculate_bill_payment_state(db, bill)
            elif event_type == "payment.failed" and payment.status == PaymentStatus.PENDING:
                payment.status = PaymentStatus.FAILED
                payment.provider_payment_id = provider_payment_id
                if bill:
                    _recalculate_bill_payment_state(db, bill)

    webhook.processed_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True, "duplicate": False, "event_id": event_id, "event_type": event_type}


def refund_bill_payment(
    db: Session,
    payment_id: str,
    payload: RefundIn,
    *,
    actor_id: str,
    actor_role: str,
) -> dict:
    payment = db.query(Payment).filter(Payment.id == payment_id).with_for_update().first()
    if not payment or payment.status != PaymentStatus.PAID:
        raise AppError(400, "PAYMENT_NOT_REFUNDABLE", "Only PAID payments can be refunded.")

    amount = to_decimal(payload.amount)
    if amount > to_decimal(payment.amount):
        raise AppError(400, "REFUND_EXCEEDS_CAPTURED", "Refund cannot exceed captured payment amount.")

    bill = db.query(Bill).filter(Bill.id == payment.bill_id).with_for_update().first()
    assert bill is not None

    payment.status = PaymentStatus.REFUNDED
    payment.notes = f"REFUNDED ({amount}): {payload.reason.strip()}"
    _recalculate_bill_payment_state(db, bill)
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="PAYMENT_REFUNDED",
        entity_type="payments",
        entity_id=payment.id,
        reason=payload.reason.strip(),
        new_values={"refund_amount": str(amount), "bill_status": bill.payment_status.value},
    )
    db.commit()
    return {
        "payment_id": payment.id,
        "status": payment.status.value,
        "bill_payment_status": bill.payment_status.value,
        "balance_due": str(bill.balance_due),
    }


def get_bill_receipt(db: Session, bill_id: str) -> dict:
    bill = (
        db.query(Bill)
        .options(selectinload(Bill.payments))
        .filter(Bill.id == bill_id)
        .first()
    )
    if not bill:
        raise AppError(404, "BILL_NOT_FOUND", "Bill not found.")
    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == bill.order_id)
        .first()
    )
    assert order is not None
    table = db.query(CafeTable).filter(CafeTable.id == order.table_id).first()
    settings = get_or_create_settings(db)

    return {
        "cafe": {
            "name": settings.cafe_name,
            "address": settings.address,
            "phone": settings.phone,
            "gstin": settings.gstin,
            "footer": settings.receipt_footer,
            "tax_mode": settings.tax_mode.value,
        },
        "bill_number": bill.bill_number,
        "order_label": format_order_number(order.order_number),
        "table_code": table.code if table else "?",
        "table_label": table.label if table else "?",
        "created_at": order.created_at.isoformat(),
        "items": [
            {
                "name": i.item_name_snapshot,
                "quantity": i.quantity,
                "unit_price": str(to_decimal(i.unit_price_snapshot)),
                "line_total": str(to_decimal(i.line_total)),
                "status": i.status.value,
            }
            for i in order.items
            if i.status != OrderItemStatus.CANCELLED
        ],
        "totals": {
            "subtotal": str(to_decimal(bill.subtotal_amount)),
            "taxable": str(to_decimal(bill.taxable_amount)),
            "cgst": str(to_decimal(bill.cgst_amount)),
            "sgst": str(to_decimal(bill.sgst_amount)),
            "tax": str(to_decimal(bill.tax_amount)),
            "service_charge": str(to_decimal(bill.service_charge)),
            "discount": str(to_decimal(bill.discount_amount)),
            "total": str(to_decimal(bill.total_amount)),
            "paid": str(to_decimal(bill.paid_amount)),
            "balance_due": str(to_decimal(bill.balance_due)),
        },
        "payment_status": bill.payment_status.value,
        "payments": [
            {
                "id": p.id,
                "method": p.method.value,
                "status": p.status.value,
                "amount": str(to_decimal(p.amount)),
                "reference_code": p.reference_code,
                "verified_at": p.verified_at.isoformat() if p.verified_at else None,
            }
            for p in bill.payments
        ],
    }
