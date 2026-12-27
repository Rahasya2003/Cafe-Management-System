from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.permissions import CurrentStaff, require_kitchen_or_owner
from app.db.session import get_db
from app.modules.kitchen.service import (
    KdsTicketOut,
    UpdateItemStatusIn,
    get_kitchen_queue,
    update_order_item_status,
)

router = APIRouter(prefix="/kitchen", tags=["kitchen"])


@router.get("/queue", response_model=list[KdsTicketOut])
def kitchen_queue(
    include_completed: bool = False,
    _: CurrentStaff = Depends(require_kitchen_or_owner),
    db: Session = Depends(get_db),
):
    return get_kitchen_queue(db, include_completed=include_completed)


@router.patch("/items/{item_id}/status")
def kitchen_update_item(
    item_id: str,
    payload: UpdateItemStatusIn,
    actor: CurrentStaff = Depends(require_kitchen_or_owner),
    db: Session = Depends(get_db),
):
    return update_order_item_status(
        db,
        item_id,
        payload.status,
        actor_id=actor.id,
        actor_role=actor.role.value,
        reason=payload.reason,
    )
