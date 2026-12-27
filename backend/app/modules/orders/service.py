from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.core.money import ZERO, compute_bill_totals, to_decimal
from app.core.realtime import get_event_publisher
from app.core.security import sha256_hex
from app.db.models import (
    Bill,
    BillType,
    DerivedOrderStatus,
    MenuItem,
    MenuModifierGroup,
    Order,
    OrderEvent,
    OrderItem,
    OrderItemEvent,
    OrderItemSource,
    OrderItemStatus,
    OrderNumberResetPolicy,
    OrderSource,
    PaymentMethod,
    PaymentStatus,
    SequenceCounter,
    TableSession,
    TableSessionStatus,
)
from app.modules.settings.service import get_or_create_settings
from app.modules.tables_qr.service import resolve_active_table_by_token


def compute_business_date(
    now_utc: datetime,
    tz_name: str = "Asia/Kolkata",
    cutoff_hour: int = 0,
    reset_policy: OrderNumberResetPolicy = OrderNumberResetPolicy.DAILY,
) -> date:
    """
    Determine cafe business service date.
    Supports midnight-crossing hours via `cutoff_hour` (e.g., 4 means 02:30 IST
    belongs to the previous day's service sequence).
    """
    if reset_policy == OrderNumberResetPolicy.NEVER:
        return date(2000, 1, 1)
    tz = ZoneInfo(tz_name)
    local_dt = now_utc.astimezone(tz)
    if cutoff_hour > 0 and local_dt.hour < cutoff_hour:
        return (local_dt - timedelta(days=1)).date()
    return local_dt.date()


def format_order_number(number: int) -> str:
    return f"#{number:03d}"


def allocate_sequence_numbers(db: Session, business_date: date) -> tuple[int, int]:
    """
    Atomically allocate next (order_number, bill_number) for `business_date`
    using MySQL `SELECT ... FOR UPDATE` row locking inside the active transaction.
    """
    dialect = db.bind.dialect.name if db.bind else "mysql"
    if dialect == "mysql":
        stmt = (
            mysql_insert(SequenceCounter)
            .values(
                business_date=business_date,
                last_order_number=0,
                last_bill_number=0,
                updated_at=datetime.now(timezone.utc),
            )
            .prefix_with("IGNORE")
        )
        db.execute(stmt)
        counter = db.execute(
            select(SequenceCounter)
            .where(SequenceCounter.business_date == business_date)
            .with_for_update()
        ).scalar_one()
    else:
        counter = db.query(SequenceCounter).filter(SequenceCounter.business_date == business_date).first()
        if not counter:
            counter = SequenceCounter(
                business_date=business_date, last_order_number=0, last_bill_number=0
            )
            db.add(counter)
            db.flush()

    counter.last_order_number += 1
    counter.last_bill_number += 1
    db.flush()
    return counter.last_order_number, counter.last_bill_number


# ---------------------------------------------------------------------------
# Request / Response Schemas
# ---------------------------------------------------------------------------


class OrderItemSelectionIn(BaseModel):
    menu_item_id: str
    quantity: int = Field(ge=1, le=50)
    modifier_ids: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=300)


class CreateCustomerOrderIn(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    payment_method: PaymentMethod = PaymentMethod.CASH
    customer_notes: str | None = Field(default=None, max_length=500)
    items: list[OrderItemSelectionIn] = Field(min_length=1, max_length=100)


class OrderItemOut(BaseModel):
    id: str
    item_name: str
    category_name: str
    quantity: int
    unit_price: Decimal
    modifiers: list[dict]
    line_total: Decimal
    notes: str | None
    status: OrderItemStatus
    source: OrderItemSource
    amendment_flag: bool


class OrderConfirmationOut(BaseModel):
    order_id: str
    order_number: int
    order_label: str
    business_date: str
    table_code: str
    table_label: str
    derived_status: DerivedOrderStatus
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    bill_number: str
    subtotal_amount: Decimal
    tax_amount: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    service_charge: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    guest_view_token: str | None = None
    items: list[OrderItemOut]
    created_at: datetime


# ---------------------------------------------------------------------------
# Order Creation (Customer QR)
# ---------------------------------------------------------------------------


def create_customer_order(
    db: Session,
    raw_table_token: str,
    payload: CreateCustomerOrderIn,
) -> OrderConfirmationOut:
    # Enforce Cash-only checkout policy
    if payload.payment_method != PaymentMethod.CASH:
        raise AppError(
            400,
            "PAYMENT_METHOD_DISABLED",
            "Only Cash payments are accepted. Please place your order with Cash.",
        )

    # 1. Validate QR token -> active table (never trusts browser table_id)
    table = resolve_active_table_by_token(db, raw_table_token)

    # 2. Idempotency check (safe double-tap handling)
    existing = db.query(Order).filter(Order.idempotency_key == payload.idempotency_key).first()
    if existing:
        if existing.table_id != table.id:
            raise AppError(409, "IDEMPOTENCY_CONFLICT", "Idempotency key belongs to another table.")
        bill = (
            db.query(Bill)
            .filter(Bill.order_id == existing.id, Bill.bill_type == BillType.PRIMARY)
            .first()
        )
        return _serialize_confirmation(existing, table.code, table.label, bill, guest_view_token=None)

    settings = get_or_create_settings(db)
    now_utc = datetime.now(timezone.utc)
    business_date = compute_business_date(
        now_utc,
        tz_name=settings.timezone,
        cutoff_hour=settings.business_day_cutoff_hour,
        reset_policy=settings.order_number_reset_policy,
    )

    # 3. Revalidate every item, modifier, availability, and server-side price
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

    unavailable_reasons: list[str] = []
    prepared_lines: list[dict] = []
    gross_subtotal = ZERO

    for sel in payload.items:
        item = items_by_id.get(sel.menu_item_id)
        if not item or item.archived_at is not None or item.is_hidden or not item.is_available:
            label = item.name if item else sel.menu_item_id
            unavailable_reasons.append(f"{label} is currently unavailable.")
            continue

        selected_mods = set(sel.modifier_ids)
        mod_snapshots: list[dict] = []
        mods_delta = ZERO
        all_mods_by_id = {}

        for grp in item.modifier_groups:
            grp_mod_ids = {m.id for m in grp.modifiers}
            chosen = [m for m in grp.modifiers if m.id in selected_mods]
            for m in grp.modifiers:
                all_mods_by_id[m.id] = m

            if len(chosen) < grp.min_select or (grp.is_required and len(chosen) < 1):
                raise AppError(
                    400,
                    "MODIFIER_REQUIRED",
                    f"Please select at least {max(1, grp.min_select)} option(s) for {grp.name} on {item.name}.",
                )
            if len(chosen) > grp.max_select:
                raise AppError(
                    400,
                    "TOO_MANY_MODIFIERS",
                    f"You can select at most {grp.max_select} option(s) for {grp.name} on {item.name}.",
                )
            for m in chosen:
                if not m.is_available:
                    unavailable_reasons.append(f"{m.name} ({item.name}) is currently unavailable.")
                    continue
                delta = to_decimal(m.price_delta)
                mods_delta += delta
                mod_snapshots.append(
                    {"group": grp.name, "name": m.name, "price_delta": str(delta)}
                )
            selected_mods -= grp_mod_ids

        if selected_mods:
            raise AppError(400, "INVALID_MODIFIER", f"Invalid modifier selected for {item.name}.")

        unit_price = to_decimal(item.price) + mods_delta
        line_total = to_decimal(unit_price * sel.quantity)
        line_tax_info = compute_bill_totals(
            line_gross_total=line_total,
            tax_rate_bps=item.tax_rate_bps,
            service_charge_bps=0,
            tax_mode=settings.tax_mode.value,
        )
        gross_subtotal += line_total

        prepared_lines.append(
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

    if unavailable_reasons:
        raise AppError(
            409,
            "ITEMS_UNAVAILABLE",
            "Some items in your cart are no longer available. Please review your cart.",
            details=unavailable_reasons,
        )

    totals = compute_bill_totals(
        line_gross_total=gross_subtotal,
        tax_rate_bps=settings.default_tax_rate_bps,
        discount_amount=ZERO,
        service_charge_bps=settings.service_charge_bps,
        tax_mode=settings.tax_mode.value,
    )

    # 4. Link ONLY to an explicitly started TableSession (never fabricate occupancy timestamps!)
    open_session = (
        db.query(TableSession)
        .filter(TableSession.table_id == table.id, TableSession.status == TableSessionStatus.OPEN)
        .first()
    )

    # 5. Atomic per-business-day order number + bill number
    order_number, bill_seq = allocate_sequence_numbers(db, business_date)
    bill_number = f"BILL-{business_date.strftime('%Y%m%d')}-{bill_seq:03d}"
    guest_view_token = secrets.token_urlsafe(24)

    order = Order(
        business_date=business_date,
        order_number=order_number,
        table_id=table.id,
        table_session_id=open_session.id if open_session else None,
        source=OrderSource.CUSTOMER_QR,
        derived_status=DerivedOrderStatus.NEW,
        payment_method_choice=payload.payment_method,
        idempotency_key=payload.idempotency_key,
        guest_view_token_hash=sha256_hex(guest_view_token),
        customer_notes=payload.customer_notes.strip() if payload.customer_notes else None,
        subtotal_amount=totals["subtotal"],
        tax_amount=totals["tax_amount"],
        service_charge=totals["service_charge"],
        discount_amount=totals["discount_amount"],
        total_amount=totals["total_amount"],
    )
    db.add(order)
    db.flush()

    for line in prepared_lines:
        oi = OrderItem(
            order_id=order.id,
            source=OrderItemSource.CUSTOMER_QR,
            amendment_flag=False,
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
                actor_id=None,
                reason="Customer QR order placed",
            )
        )

    # Payment starts UNPAID truthfully for BOTH Cash and UPI/QR
    bill = Bill(
        bill_number=bill_number,
        order_id=order.id,
        bill_type=BillType.PRIMARY,
        subtotal_amount=totals["subtotal"],
        taxable_amount=totals["taxable_amount"],
        cgst_amount=totals["cgst_amount"],
        sgst_amount=totals["sgst_amount"],
        tax_amount=totals["tax_amount"],
        service_charge=totals["service_charge"],
        discount_amount=totals["discount_amount"],
        total_amount=totals["total_amount"],
        paid_amount=ZERO,
        balance_due=totals["total_amount"],
        payment_status=PaymentStatus.UNPAID,
    )
    db.add(bill)
    db.add(
        OrderEvent(
            order_id=order.id,
            event_type="ORDER_CREATED",
            actor_role="GUEST",
            new_value_json={
                "order_number": order_number,
                "table_code": table.code,
                "payment_method": payload.payment_method.value,
                "total_amount": str(totals["total_amount"]),
                "occupancy_started": open_session is not None,
            },
        )
    )

    db.commit()
    db.refresh(order)
    db.refresh(bill)

    # 6. Emit realtime event STRICTLY AFTER DB commit
    get_event_publisher().publish(
        channels=["kitchen", "manager", "owner"],
        event_type="order.created",
        payload={
            "order_id": order.id,
            "order_number": order.order_number,
            "order_label": format_order_number(order.order_number),
            "table_code": table.code,
            "table_label": table.label,
            "derived_status": order.derived_status.value,
            "created_at": order.created_at.isoformat(),
        },
    )

    return _serialize_confirmation(order, table.code, table.label, bill, guest_view_token=guest_view_token)


def get_guest_order(
    db: Session,
    raw_table_token: str,
    order_id: str,
    guest_view_token: str,
) -> OrderConfirmationOut:
    """Strictly table- and order-token-scoped read — prevents guessing other tables' orders."""
    table = resolve_active_table_by_token(db, raw_table_token)
    order = (
        db.query(Order)
        .options(selectinload(Order.items))
        .filter(Order.id == order_id, Order.table_id == table.id)
        .first()
    )
    if not order or order.guest_view_token_hash != sha256_hex(guest_view_token):
        raise AppError(404, "ORDER_NOT_FOUND", "Order not found for this table.")
    bill = (
        db.query(Bill)
        .filter(Bill.order_id == order.id, Bill.bill_type == BillType.PRIMARY)
        .first()
    )
    return _serialize_confirmation(order, table.code, table.label, bill, guest_view_token=None)


def _serialize_confirmation(
    order: Order,
    table_code: str,
    table_label: str,
    bill: Bill | None,
    *,
    guest_view_token: str | None,
) -> OrderConfirmationOut:
    return OrderConfirmationOut(
        order_id=order.id,
        order_number=order.order_number,
        order_label=format_order_number(order.order_number),
        business_date=order.business_date.isoformat(),
        table_code=table_code,
        table_label=table_label,
        derived_status=order.derived_status,
        payment_method=order.payment_method_choice,
        payment_status=bill.payment_status if bill else PaymentStatus.UNPAID,
        bill_number=bill.bill_number if bill else "",
        subtotal_amount=to_decimal(order.subtotal_amount),
        tax_amount=to_decimal(order.tax_amount),
        cgst_amount=to_decimal(bill.cgst_amount) if bill else ZERO,
        sgst_amount=to_decimal(bill.sgst_amount) if bill else ZERO,
        service_charge=to_decimal(order.service_charge),
        discount_amount=to_decimal(order.discount_amount),
        total_amount=to_decimal(order.total_amount),
        guest_view_token=guest_view_token,
        items=[
            OrderItemOut(
                id=i.id,
                item_name=i.item_name_snapshot,
                category_name=i.category_name_snapshot,
                quantity=i.quantity,
                unit_price=to_decimal(i.unit_price_snapshot),
                modifiers=i.modifiers_snapshot_json or [],
                line_total=to_decimal(i.line_total),
                notes=i.notes,
                status=i.status,
                source=i.source,
                amendment_flag=i.amendment_flag,
            )
            for i in order.items
        ],
        created_at=order.created_at,
    )
