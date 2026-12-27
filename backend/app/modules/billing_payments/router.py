from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.permissions import CurrentStaff, require_manager_or_owner, require_owner
from app.db.session import get_db
from app.modules.billing_payments.service import (
    CreateGatewayOrderIn,
    RecordPaymentIn,
    RefundIn,
    create_gateway_payment_order,
    get_bill_receipt,
    process_razorpay_webhook,
    record_staff_payment,
    refund_bill_payment,
)

router = APIRouter(tags=["billing-payments"])


@router.get("/bills/{bill_id}/receipt")
def bill_receipt(
    bill_id: str,
    _: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return get_bill_receipt(db, bill_id)


@router.post("/bills/{bill_id}/payments", status_code=201)
def bill_record_payment(
    bill_id: str,
    payload: RecordPaymentIn,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return record_staff_payment(
        db, bill_id, payload, actor_id=actor.id, actor_role=actor.role.value
    )


@router.post("/bills/{bill_id}/gateway-order", status_code=201)
def bill_create_gateway_order(
    bill_id: str,
    payload: CreateGatewayOrderIn,
    db: Session = Depends(get_db),
):
    return create_gateway_payment_order(db, bill_id, payload)


@router.post("/payments/{payment_id}/refund")
def payment_refund(
    payment_id: str,
    payload: RefundIn,
    actor: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return refund_bill_payment(
        db, payment_id, payload, actor_id=actor.id, actor_role=actor.role.value
    )


@router.post("/webhooks/razorpay")
async def webhook_razorpay(
    request: Request,
    x_razorpay_signature: str = Header(default=""),
    db: Session = Depends(get_db),
):
    # Read EXACT raw body bytes for HMAC-SHA256 verification
    raw_body = await request.body()
    return process_razorpay_webhook(db, raw_body, x_razorpay_signature)
