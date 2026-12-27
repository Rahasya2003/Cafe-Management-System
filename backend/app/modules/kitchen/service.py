from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.core.realtime import get_event_publisher
from app.db.models import (
    CafeTable,
    DerivedOrderStatus,
    Order,
    OrderAmendment,
    OrderEvent,
    OrderItem,
    OrderItemEvent,
    OrderItemStatus,
)
from app.modules.audit.service import record_audit_log
from app.modules.orders.service import format_order_number

ALLOWED_ITEM_TRANSITIONS: dict[OrderItemStatus, set[OrderItemStatus]] = {
    OrderItemStatus.NEW: {OrderItemStatus.IN_PROGRESS, OrderItemStatus.CANCELLED},
    OrderItemStatus.IN_PROGRESS: {OrderItemStatus.READY, OrderItemStatus.CANCELLED},
    OrderItemStatus.READY: {OrderItemStatus.DELIVERED, OrderItemStatus.CANCELLED},
    OrderItemStatus.DELIVERED: set(),
    OrderItemStatus.CANCELLED: set(),
}


def derive_order_status(statuses: list[OrderItemStatus]) -> DerivedOrderStatus:
    """Derive overall order state from active (non-cancelled) line items."""
    if not statuses:
        return DerivedOrderStatus.CANCELLED
    active = [s for s in statuses if s != OrderItemStatus.CANCELLED]
    if not active:
        return DerivedOrderStatus.CANCELLED
    delivered_count = sum(1 for s in active if s == OrderItemStatus.DELIVERED)
    if delivered_count == len(active):
        return DerivedOrderStatus.DELIVERED
    if delivered_count > 0:
        return DerivedOrderStatus.PARTIALLY_DELIVERED
    if all(s == OrderItemStatus.NEW for s in active):
        return DerivedOrderStatus.NEW
    return DerivedOrderStatus.IN_PROGRESS


class KdsItemOut(BaseModel):
    id: str
    item_name: str
    quantity: int
    modifiers: list[dict]
    notes: str | None
    status: OrderItemStatus
    amendment_flag: bool
    in_progress_at: datetime | None
    ready_at: datetime | None
    delivered_at: datetime | None


class KdsTicketOut(BaseModel):
    ticket_id: str
    ticket_type: str  # "ORDER" | "AMENDMENT"
    order_id: str
    order_number: int
    order_label: str  # "#001" or "#001 · Add-on #1"
    amendment_seq: int | None
    table_code: str  # secondary context
    table_label: str
    derived_status: DerivedOrderStatus
    customer_notes: str | None
    created_at: datetime
    pending_items: list[KdsItemOut]
    delivered_items: list[KdsItemOut]
    cancelled_items: list[KdsItemOut]


class UpdateItemStatusIn(BaseModel):
    status: OrderItemStatus
    reason: str | None = Field(default=None, max_length=300)


def _to_kds_item(item: OrderItem) -> KdsItemOut:
    return KdsItemOut(
        id=item.id,
        item_name=item.item_name_snapshot,
        quantity=item.quantity,
        modifiers=item.modifiers_snapshot_json or [],
        notes=item.notes,
        status=item.status,
        amendment_flag=item.amendment_flag,
        in_progress_at=item.in_progress_at,
        ready_at=item.ready_at,
        delivered_at=item.delivered_at,
    )


def _split_items(items: list[OrderItem]) -> tuple[list[KdsItemOut], list[KdsItemOut], list[KdsItemOut]]:
    pending: list[KdsItemOut] = []
    delivered: list[KdsItemOut] = []
    cancelled: list[KdsItemOut] = []
    for item in items:
        dto = _to_kds_item(item)
        if item.status == OrderItemStatus.DELIVERED:
            delivered.append(dto)
        elif item.status == OrderItemStatus.CANCELLED:
            cancelled.append(dto)
        else:
            pending.append(dto)
    return pending, delivered, cancelled


def get_kitchen_queue(db: Session, *, include_completed: bool = False) -> list[KdsTicketOut]:
    """
    Return chronological oldest-first kitchen tickets (base orders + linked amendment tickets).
    NEVER groups or sorts primarily by table.
    """
    orders = (
        db.query(Order)
        .options(selectinload(Order.items), selectinload(Order.amendments))
        .all()
    )
    table_ids = {o.table_id for o in orders}
    tables = (
        {t.id: t for t in db.query(CafeTable).filter(CafeTable.id.in_(table_ids)).all()}
        if table_ids
        else {}
    )

    tickets: list[KdsTicketOut] = []
    for order in orders:
        table = tables.get(order.table_id)
        table_code = table.code if table else "?"
        table_label = table.label if table else "?"

        base_items = [i for i in order.items if i.amendment_id is None]
        if base_items:
            pending, delivered, cancelled = _split_items(base_items)
            if include_completed or pending:
                tickets.append(
                    KdsTicketOut(
                        ticket_id=f"order:{order.id}",
                        ticket_type="ORDER",
                        order_id=order.id,
                        order_number=order.order_number,
                        order_label=format_order_number(order.order_number),
                        amendment_seq=None,
                        table_code=table_code,
                        table_label=table_label,
                        derived_status=order.derived_status,
                        customer_notes=order.customer_notes,
                        created_at=order.created_at,
                        pending_items=pending,
                        delivered_items=delivered,
                        cancelled_items=cancelled,
                    )
                )

        # Linked amendment tickets appear chronologically by their own created_at
        for amend in sorted(order.amendments, key=lambda a: (a.created_at, a.amendment_seq)):
            amend_items = [i for i in order.items if i.amendment_id == amend.id]
            if not amend_items:
                continue
            pending, delivered, cancelled = _split_items(amend_items)
            if include_completed or pending:
                tickets.append(
                    KdsTicketOut(
                        ticket_id=f"amend:{amend.id}",
                        ticket_type="AMENDMENT",
                        order_id=order.id,
                        order_number=order.order_number,
                        order_label=f"{format_order_number(order.order_number)} · Add-on #{amend.amendment_seq}",
                        amendment_seq=amend.amendment_seq,
                        table_code=table_code,
                        table_label=table_label,
                        derived_status=order.derived_status,
                        customer_notes=amend.notes,
                        created_at=amend.created_at,
                        pending_items=pending,
                        delivered_items=delivered,
                        cancelled_items=cancelled,
                    )
                )

    tickets.sort(key=lambda t: (t.created_at, t.order_number, t.amendment_seq or 0))
    return tickets


def update_order_item_status(
    db: Session,
    item_id: str,
    target: OrderItemStatus,
    *,
    actor_id: str,
    actor_role: str,
    reason: str | None = None,
) -> dict:
    item = (
        db.query(OrderItem)
        .filter(OrderItem.id == item_id)
        .with_for_update()
        .first()
    )
    if not item:
        raise AppError(404, "ORDER_ITEM_NOT_FOUND", "Order item not found.")

    if target == item.status:
        order = db.query(Order).filter(Order.id == item.order_id).first()
        return {
            "order_item_id": item.id,
            "item_status": item.status.value,
            "order_id": item.order_id,
            "derived_status": order.derived_status.value if order else "",
        }

    allowed = ALLOWED_ITEM_TRANSITIONS.get(item.status, set())
    if target not in allowed:
        raise AppError(
            409,
            "INVALID_STATE_TRANSITION",
            f"Cannot transition item from {item.status.value} to {target.value}.",
        )

    if target == OrderItemStatus.CANCELLED and not (reason and reason.strip()):
        raise AppError(400, "REASON_REQUIRED", "A reason is required to cancel an order item.")

    prev_status = item.status
    now = datetime.now(timezone.utc)
    item.status = target
    if target == OrderItemStatus.IN_PROGRESS:
        item.in_progress_at = now
    elif target == OrderItemStatus.READY:
        item.ready_at = now
    elif target == OrderItemStatus.DELIVERED:
        item.delivered_at = now
    elif target == OrderItemStatus.CANCELLED:
        item.cancelled_at = now

    db.add(
        OrderItemEvent(
            order_item_id=item.id,
            from_status=prev_status,
            to_status=target,
            actor_id=actor_id,
            reason=reason.strip() if reason else None,
        )
    )

    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == item.order_id)
        .with_for_update()
        .first()
    )
    assert order is not None

    prev_order_status = order.derived_status
    if order.first_kitchen_action_at is None and target in {
        OrderItemStatus.IN_PROGRESS,
        OrderItemStatus.READY,
        OrderItemStatus.DELIVERED,
    }:
        order.first_kitchen_action_at = now

    new_order_status = derive_order_status([i.status for i in order.items])
    order.derived_status = new_order_status

    active_items = [i for i in order.items if i.status != OrderItemStatus.CANCELLED]
    if active_items and all(
        i.status in {OrderItemStatus.READY, OrderItemStatus.DELIVERED} for i in active_items
    ):
        if order.ready_at is None:
            order.ready_at = now
    if new_order_status == DerivedOrderStatus.DELIVERED and order.fully_delivered_at is None:
        order.fully_delivered_at = now

    if new_order_status != prev_order_status:
        db.add(
            OrderEvent(
                order_id=order.id,
                event_type="ORDER_STATUS_DERIVED",
                actor_id=actor_id,
                actor_role=actor_role,
                old_value_json={"derived_status": prev_order_status.value},
                new_value_json={"derived_status": new_order_status.value},
            )
        )

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="ORDER_ITEM_STATUS_CHANGED",
        entity_type="order_items",
        entity_id=item.id,
        reason=reason,
        old_values={"status": prev_status.value},
        new_values={"status": target.value, "derived_order_status": new_order_status.value},
    )
    db.commit()

    get_event_publisher().publish(
        channels=["kitchen", "manager", "owner"],
        event_type="order.item_status_changed",
        payload={
            "order_id": order.id,
            "order_item_id": item.id,
            "from_status": prev_status.value,
            "to_status": target.value,
            "derived_status": new_order_status.value,
        },
    )

    return {
        "order_item_id": item.id,
        "item_status": target.value,
        "order_id": order.id,
        "derived_status": new_order_status.value,
    }
