from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.permissions import CurrentStaff, require_manager_or_owner, require_owner
from app.db.session import get_db
from app.modules.orders.amendments import (
    AddAmendmentIn,
    ManagerOrderRowOut,
    add_order_amendment,
    list_manager_orders,
    reopen_paid_bill,
)
from app.modules.orders.service import (
    CreateCustomerOrderIn,
    OrderConfirmationOut,
    create_customer_order,
    get_guest_order,
)

router = APIRouter(tags=["orders"])


@router.post(
    "/menu/{token}/orders",
    response_model=OrderConfirmationOut,
    status_code=201,
)
def post_customer_order(
    token: str,
    payload: CreateCustomerOrderIn,
    db: Session = Depends(get_db),
):
    return create_customer_order(db, token, payload)


@router.get(
    "/menu/{token}/orders/{order_id}",
    response_model=OrderConfirmationOut,
)
def get_customer_order(
    token: str,
    order_id: str,
    view_token: str = Query(min_length=16),
    db: Session = Depends(get_db),
):
    return get_guest_order(db, token, order_id, view_token)


@router.get("/orders", response_model=list[ManagerOrderRowOut])
def manager_list_orders(
    limit: int = 100,
    _: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return list_manager_orders(db, limit=limit)


@router.post("/orders/{order_id}/amendments", status_code=201)
def manager_add_amendment(
    order_id: str,
    payload: AddAmendmentIn,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return add_order_amendment(
        db, order_id, payload, actor_id=actor.id, actor_role=actor.role.value
    )


class ReopenBillIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/bills/{bill_id}/reopen")
def owner_reopen_bill(
    bill_id: str,
    payload: ReopenBillIn,
    actor: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return reopen_paid_bill(
        db, bill_id, payload.reason, actor_id=actor.id, actor_role=actor.role.value
    )
