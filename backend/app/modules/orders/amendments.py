from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.core.money import ZERO, compute_bill_totals, to_decimal
from app.core.realtime import get_event_publisher
from app.db.models import (
    Bill,
    BillType,
    CafeTable,
    DerivedOrderStatus,
    MenuItem,
    MenuModifierGroup,
    Order,
    OrderAmendment,
    OrderEvent,
    OrderItem,
    OrderItemEvent,
    OrderItemSource,
    OrderItemStatus,
    PaymentStatus,
)
from app.modules.audit.service import record_audit_log
from app.modules.kitchen.service import derive_order_status
from app.modules.orders.service import (
    OrderItemSelectionIn,
    allocate_sequence_numbers,
    format_order_number,
)
from app.modules.settings.service import get_or_create_settings


class AddAmendmentIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=300)
    create_additional_bill_if_paid: bool = False
    items: list[OrderItemSelectionIn] = Field(min_length=1, max_length=50)


class ManagerOrderRowOut(BaseModel):
    order_id: str
    order_number: int
    order_label: str
    business_date: str
    table_code: str
    table_label: str
    derived_status: DerivedOrderStatus
    payment_method: str
    payment_status: str
    bill_id: str | None
    bill_number: str | None
    total_amount: Decimal
    paid_amount: Decimal
    balance_due: Decimal
    amendment_count: int
    pending_items_count: int
    delivered_items_count: int
    created_at: datetime


def list_manager_orders(db: Session, *, limit: int = 100) -> list[ManagerOrderRowOut]:
    capped = min(max(limit, 1), 300)
    orders = (
        db.query(Order)
        .options(selectinload(Order.items), selectinload(Order.amendments))
        .order_by(Order.created_at.desc())
        .limit(capped)
        .all()
    )
    if not orders:
        return []

    table_ids = {o.table_id for o in orders}
    order_ids = [o.id for o in orders]
    tables = {t.id: t for t in db.query(CafeTable).filter(CafeTable.id.in_(table_ids)).all()}
    bills = (
        db.query(Bill)
        .filter(Bill.order_id.in_(order_ids), Bill.bill_type == BillType.PRIMARY)
        .all()
    )
    bill_by_order = {b.order_id: b for b in bills}

    out: list[ManagerOrderRowOut] = []
    for o in orders:
        t = tables.get(o.table_id)
        b = bill_by_order.get(o.id)
        delivered = sum(1 for i in o.items if i.status == OrderItemStatus.DELIVERED)
        pending = sum(
            1
            for i in o.items
            if i.status in {OrderItemStatus.NEW, OrderItemStatus.IN_PROGRESS, OrderItemStatus.READY}
        )
        out.append(
            ManagerOrderRowOut(
                order_id=o.id,
                order_number=o.order_number,
                order_label=format_order_number(o.order_number),
                business_date=o.business_date.isoformat(),
                table_code=t.code if t else "?",
                table_label=t.label if t else "?",
                derived_status=o.derived_status,
                payment_method=o.payment_method_choice.value,
                payment_status=b.payment_status.value if b else PaymentStatus.UNPAID.value,
                bill_id=b.id if b else None,
                bill_number=b.bill_number if b else None,
                total_amount=to_decimal(b.total_amount if b else o.total_amount),
                paid_amount=to_decimal(b.paid_amount) if b else ZERO,
                balance_due=to_decimal(b.balance_due if b else o.total_amount),
                amendment_count=len(o.amendments),
                pending_items_count=pending,
                delivered_items_count=delivered,
                created_at=o.created_at,
            )
        )
    return out


def add_order_amendment(
    db: Session,
    order_id: str,
    payload: AddAmendmentIn,
    *,
    actor_id: str,
    actor_role: str,
) -> dict:
    """
    Manager manual item addition:
    - Keeps original order number (#00X)
    - Creates linked `order_amendments` extra kitchen ticket (#00X · Add-on #1)
    - Recalculates bill OR creates ADDITIONAL_CHARGE bill if primary bill is already PAID
    - Records full audit & order event history
    """
    order = (
        db.query(Order)
        .options(selectinload(Order.items), selectinload(Order.amendments))
        .filter(Order.id == order_id)
        .with_for_update()
        .first()
    )
    if not order:
        raise AppError(404, "ORDER_NOT_FOUND", "Order not found.")

    primary_bill = (
        db.query(Bill)
        .filter(Bill.order_id == order.id, Bill.bill_type == BillType.PRIMARY)
        .with_for_update()
        .first()
    )
    bill_is_paid = primary_bill is not None and primary_bill.payment_status == PaymentStatus.PAID
    if bill_is_paid and not payload.create_additional_bill_if_paid:
        raise AppError(
            409,
            "BILL_ALREADY_PAID",
            "This bill is already paid. Set create_additional_bill_if_paid=true or ask the Owner to reopen the bill.",
        )

    settings = get_or_create_settings(db)
    requested_ids = list({i.menu_item_id for i in payload.items})
    db_items = (
        db.query(MenuItem)
        .options(
            selectinload(MenuItem.category),
            selectinload(MenuItem.modifier_groups).selectinload(MenuModifierGroup.modifiers),
        )
        .filter(MenuItem.id.in_(requested_ids))
        .all()
    )
    items_by_id = {i.id: i for i in db_items}

    prepared: list[dict] = []
    added_gross = ZERO
    for sel in payload.items:
        item = items_by_id.get(sel.menu_item_id)
        if not item or item.archived_at is not None or not item.is_available:
            label = item.name if item else sel.menu_item_id
            raise AppError(409, "ITEM_UNAVAILABLE", f"{label} is currently unavailable.")

        mod_snapshots: list[dict] = []
        mods_delta = ZERO
        chosen_ids = set(sel.modifier_ids)
        for grp in item.modifier_groups:
            for m in grp.modifiers:
                if m.id in chosen_ids:
                    if not m.is_available:
                        raise AppError(409, "MODIFIER_UNAVAILABLE", f"{m.name} is unavailable.")
                    delta = to_decimal(m.price_delta)
                    mods_delta += delta
                    mod_snapshots.append(
                        {"group": grp.name, "name": m.name, "price_delta": str(delta)}
                    )

        unit_price = to_decimal(item.price) + mods_delta
        line_total = to_decimal(unit_price * sel.quantity)
        line_tax_info = compute_bill_totals(
            line_gross_total=line_total,
            tax_rate_bps=item.tax_rate_bps,
            service_charge_bps=0,
            tax_mode=settings.tax_mode.value,
        )
        added_gross += line_total
        prepared.append(
            {
                "menu_item_id": item.id,
                "item_name_snapshot": item.name,
                "category_name_snapshot": item.category.name if item.category else "",
                "unit_price_snapshot": unit_price,
                "modifiers_snapshot_json": mod_snapshots,
                "tax_rate_bps_snapshot": item.tax_rate_bps,
                "quantity": sel.quantity,
                "line_subtotal": line_tax_info["taxable_amount"],
                "line_tax": line_tax_info["tax_amount"],
                "line_total": line_tax_info["total_amount"],
                "notes": sel.notes.strip() if sel.notes else None,
            }
        )

    max_seq = (
        db.query(func.max(OrderAmendment.amendment_seq))
        .filter(OrderAmendment.order_id == order.id)
        .scalar()
        or 0
    )
    amendment = OrderAmendment(
        order_id=order.id,
        amendment_seq=int(max_seq) + 1,
        reason=payload.reason.strip() if payload.reason else "Manager manual addition",
        notes=payload.notes.strip() if payload.notes else None,
        created_by_id=actor_id,
    )
    db.add(amendment)
    db.flush()

    for line in prepared:
        oi = OrderItem(
            order_id=order.id,
            amendment_id=amendment.id,
            source=OrderItemSource.MANAGER_ADDITION,
            amendment_flag=True,
            status=OrderItemStatus.NEW,
            **line,
        )
        db.add(oi)
        db.flush()
        db.add(
            OrderItemEvent(
                order_item_id=oi.id,
                from_status=None,
                to_status=OrderItemStatus.NEW,
                actor_id=actor_id,
                reason=f"Added in amendment #{amendment.amendment_seq}",
            )
        )

    old_total = to_decimal(order.total_amount)
    db.flush()
    db.refresh(order, ["items"])

    # Recalculate order total from all non-cancelled lines
    active_gross = sum(
        (to_decimal(i.line_total) for i in order.items if i.status != OrderItemStatus.CANCELLED),
        ZERO,
    )
    new_totals = compute_bill_totals(
        line_gross_total=active_gross,
        tax_rate_bps=settings.default_tax_rate_bps,
        discount_amount=to_decimal(order.discount_amount),
        service_charge_bps=settings.service_charge_bps,
        tax_mode=settings.tax_mode.value,
    )
    order.subtotal_amount = new_totals["subtotal"]
    order.tax_amount = new_totals["tax_amount"]
    order.service_charge = new_totals["service_charge"]
    order.total_amount = new_totals["total_amount"]
    order.derived_status = derive_order_status([i.status for i in order.items])

    created_bill_number: str | None = None
    if bill_is_paid:
        _, bill_seq = allocate_sequence_numbers(db, order.business_date)
        extra_totals = compute_bill_totals(
            line_gross_total=added_gross,
            tax_rate_bps=settings.default_tax_rate_bps,
            service_charge_bps=settings.service_charge_bps,
            tax_mode=settings.tax_mode.value,
        )
        created_bill_number = f"ADD-{order.business_date.strftime('%Y%m%d')}-{bill_seq:03d}"
        db.add(
            Bill(
                bill_number=created_bill_number,
                order_id=order.id,
                bill_type=BillType.ADDITIONAL_CHARGE,
                subtotal_amount=extra_totals["subtotal"],
                taxable_amount=extra_totals["taxable_amount"],
                cgst_amount=extra_totals["cgst_amount"],
                sgst_amount=extra_totals["sgst_amount"],
                tax_amount=extra_totals["tax_amount"],
                service_charge=extra_totals["service_charge"],
                discount_amount=ZERO,
                total_amount=extra_totals["total_amount"],
                paid_amount=ZERO,
                balance_due=extra_totals["total_amount"],
                payment_status=PaymentStatus.UNPAID,
            )
        )
    elif primary_bill is not None:
        primary_bill.subtotal_amount = new_totals["subtotal"]
        primary_bill.taxable_amount = new_totals["taxable_amount"]
        primary_bill.cgst_amount = new_totals["cgst_amount"]
        primary_bill.sgst_amount = new_totals["sgst_amount"]
        primary_bill.tax_amount = new_totals["tax_amount"]
        primary_bill.service_charge = new_totals["service_charge"]
        primary_bill.total_amount = new_totals["total_amount"]
        paid = to_decimal(primary_bill.paid_amount)
        primary_bill.balance_due = max(ZERO, new_totals["total_amount"] - paid)
        if paid > ZERO and primary_bill.balance_due > ZERO:
            primary_bill.payment_status = PaymentStatus.PARTIALLY_PAID

    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="ORDER_AMENDED",
            actor_id=actor_id,
            actor_role=actor_role,
            reason=amendment.reason,
            old_value_json={"total_amount": str(old_total)},
            new_value_json={
                "amendment_seq": amendment.amendment_seq,
                "added_items": len(prepared),
                "total_amount": str(order.total_amount),
                "additional_bill_number": created_bill_number,
            },
        )
    )
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="ORDER_AMENDED",
        entity_type="order_amendments",
        entity_id=amendment.id,
        reason=amendment.reason,
        old_values={"total_amount": str(old_total)},
        new_values={
            "order_label": format_order_number(order.order_number),
            "amendment_seq": amendment.amendment_seq,
            "total_amount": str(order.total_amount),
        },
    )
    db.commit()

    ticket_label = f"{format_order_number(order.order_number)} · Add-on #{amendment.amendment_seq}"
    get_event_publisher().publish(
        channels=["kitchen", "manager", "owner"],
        event_type="order.amendment_created",
        payload={
            "order_id": order.id,
            "amendment_id": amendment.id,
            "order_label": ticket_label,
            "total_amount": str(order.total_amount),
        },
    )
    return {
        "amendment_id": amendment.id,
        "order_id": order.id,
        "ticket_label": ticket_label,
        "amendment_seq": amendment.amendment_seq,
        "new_order_total": str(order.total_amount),
        "additional_bill_number": created_bill_number,
    }


def reopen_paid_bill(
    db: Session,
    bill_id: str,
    reason: str,
    *,
    actor_id: str,
    actor_role: str,
) -> dict:
    if not reason.strip():
        raise AppError(400, "REASON_REQUIRED", "A reason is required to reopen a settled bill.")
    bill = db.query(Bill).filter(Bill.id == bill_id).with_for_update().first()
    if not bill:
        raise AppError(404, "BILL_NOT_FOUND", "Bill not found.")
    old_status = bill.payment_status.value
    bill.payment_status = PaymentStatus.PARTIALLY_PAID if to_decimal(bill.paid_amount) > ZERO else PaymentStatus.UNPAID
    bill.reopened_reason = reason.strip()
    bill.reopened_by_id = actor_id
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="BILL_REOPENED",
        entity_type="bills",
        entity_id=bill.id,
        reason=reason.strip(),
        old_values={"payment_status": old_status},
        new_values={"payment_status": bill.payment_status.value},
    )
    db.commit()
    return {"bill_id": bill.id, "payment_status": bill.payment_status.value, "reopened_reason": bill.reopened_reason}
