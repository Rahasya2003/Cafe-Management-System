from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from datetime import date, datetime, timezone

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy.orm import Session, selectinload

from app.core.money import to_decimal
from app.db.models import Bill, BillType, CafeTable, Order, Payment, TableSession
from app.modules.analytics.service import _minutes_between

MASTER_COLUMNS = [
    "order_id",
    "order_number",
    "business_date",
    "created_at",
    "table_id",
    "table_number",
    "order_item_id",
    "item_name_snapshot",
    "category",
    "quantity",
    "unit_price_snapshot",
    "line_total",
    "item_status",
    "item_in_progress_at",
    "item_ready_at",
    "item_delivered_at",
    "item_cancelled_at",
    "order_status",
    "payment_method",
    "payment_status",
    "bill_subtotal",
    "tax",
    "discount",
    "total",
    "paid_amount",
    "balance_due",
    "paid_at",
    "table_occupied_from",
    "table_cleared_at",
    "minutes_to_first_kitchen_action",
    "minutes_to_ready",
    "minutes_to_delivered",
    "created_source",
    "amendment_flag",
]

DATA_DICTIONARY_ROWS = [
    ("order_id", "string", "Stable internal unique order ID."),
    ("order_number", "integer", "Human-readable daily sequence number (#001, #002...)."),
    ("business_date", "date", "Cafe service date adjusted for cutoff hour."),
    ("unit_price_snapshot", "numeric(12,2)", "Immutable unit price captured at order time (numeric, no currency text)."),
    ("line_total", "numeric(12,2)", "Quantity * unit_price_snapshot (tax-inclusive default)."),
    ("minutes_to_first_kitchen_action", "numeric", "Minutes from order created_at to first item status update."),
    ("minutes_to_ready", "numeric", "Minutes from order created_at until all active items reached Ready."),
    ("minutes_to_delivered", "numeric", "Minutes from order created_at until all active items reached Delivered."),
    ("table_occupied_from", "datetime (UTC)", "Explicit manual table occupy timestamp (blank if order arrived before occupy)."),
    ("amendment_flag", "boolean", "True when item was added via Manager manual amendment ticket."),
]


def _load_filtered_dataset(
    db: Session,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
):
    q = db.query(Order).options(selectinload(Order.items))
    if start_date:
        q = q.filter(Order.business_date >= start_date)
    if end_date:
        q = q.filter(Order.business_date <= end_date)
    tables = {t.id: t for t in db.query(CafeTable).all()}
    if table_code:
        tids = [tid for tid, t in tables.items() if t.code == table_code.upper()]
        q = q.filter(Order.table_id.in_(tids or ["__none__"]))
    orders = q.order_by(Order.created_at).all()

    order_ids = [o.id for o in orders]
    bills = (
        db.query(Bill).options(selectinload(Bill.payments)).filter(Bill.order_id.in_(order_ids)).all()
        if order_ids
        else []
    )
    primary_bill_by_order = {b.order_id: b for b in bills if b.bill_type == BillType.PRIMARY}
    sess_ids = {o.table_session_id for o in orders if o.table_session_id}
    sessions = (
        {s.id: s for s in db.query(TableSession).filter(TableSession.id.in_(sess_ids)).all()}
        if sess_ids
        else {}
    )
    return orders, tables, primary_bill_by_order, bills, sessions


def _master_rows(orders, tables, bill_by_order, sessions) -> list[list]:
    rows: list[list] = []
    for o in orders:
        t = tables.get(o.table_id)
        b = bill_by_order.get(o.id)
        s = sessions.get(o.table_session_id) if o.table_session_id else None
        paid_at = next(
            (p.verified_at.isoformat() for p in (b.payments if b else []) if p.verified_at),
            "",
        )
        m_first = _minutes_between(o.created_at, o.first_kitchen_action_at)
        m_ready = _minutes_between(o.created_at, o.ready_at)
        m_del = _minutes_between(o.created_at, o.fully_delivered_at)

        for it in o.items:
            rows.append(
                [
                    o.id,
                    o.order_number,
                    o.business_date.isoformat(),
                    o.created_at.isoformat(),
                    o.table_id,
                    t.code if t else "",
                    it.id,
                    it.item_name_snapshot,
                    it.category_name_snapshot,
                    it.quantity,
                    float(to_decimal(it.unit_price_snapshot)),
                    float(to_decimal(it.line_total)),
                    it.status.value,
                    it.in_progress_at.isoformat() if it.in_progress_at else "",
                    it.ready_at.isoformat() if it.ready_at else "",
                    it.delivered_at.isoformat() if it.delivered_at else "",
                    it.cancelled_at.isoformat() if it.cancelled_at else "",
                    o.derived_status.value,
                    o.payment_method_choice.value,
                    b.payment_status.value if b else "UNPAID",
                    float(to_decimal(b.subtotal_amount if b else o.subtotal_amount)),
                    float(to_decimal(b.tax_amount if b else o.tax_amount)),
                    float(to_decimal(b.discount_amount if b else o.discount_amount)),
                    float(to_decimal(b.total_amount if b else o.total_amount)),
                    float(to_decimal(b.paid_amount)) if b else 0.0,
                    float(to_decimal(b.balance_due if b else o.total_amount)),
                    paid_at,
                    s.occupied_from.isoformat() if (s and s.occupied_from) else "",
                    s.cleared_at.isoformat() if (s and s.cleared_at) else "",
                    m_first if m_first is not None else "",
                    m_ready if m_ready is not None else "",
                    m_del if m_del is not None else "",
                    it.source.value,
                    bool(it.amendment_flag),
                ]
            )
    return rows


def preview_export_counts(
    db: Session,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
) -> dict:
    orders, _, _, bills, _ = _load_filtered_dataset(
        db, start_date=start_date, end_date=end_date, table_code=table_code
    )
    item_rows = sum(len(o.items) for o in orders)
    payment_rows = sum(len(b.payments) for b in bills)
    return {
        "order_item_rows": item_rows,
        "orders_rows": len(orders),
        "payment_rows": payment_rows,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def stream_master_csv(
    db: Session,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
) -> Iterator[str]:
    orders, tables, bill_by_order, _, sessions = _load_filtered_dataset(
        db, start_date=start_date, end_date=end_date, table_code=table_code
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(MASTER_COLUMNS)
    yield "\ufeff" + buf.getvalue()  # UTF-8 BOM for clean Excel opening
    buf.seek(0)
    buf.truncate(0)

    for row in _master_rows(orders, tables, bill_by_order, sessions):
        writer.writerow(row)
        yield buf.getvalue()
        buf.seek(0)
        buf.truncate(0)


def build_master_xlsx_bytes(
    db: Session,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
) -> bytes:
    """Build 6-sheet Excel workbook strictly matching PDF Section 9."""
    orders, tables, bill_by_order, bills, sessions = _load_filtered_dataset(
        db, start_date=start_date, end_date=end_date, table_code=table_code
    )
    wb = Workbook()
    bold = Font(bold=True)

    # 1. Master_Order_Items
    ws1 = wb.active
    ws1.title = "Master_Order_Items"
    ws1.append(MASTER_COLUMNS)
    for cell in ws1[1]:
        cell.font = bold
    for row in _master_rows(orders, tables, bill_by_order, sessions):
        ws1.append(row)

    # 2. Orders_Summary
    ws2 = wb.create_sheet("Orders_Summary")
    ws2.append(["order_id", "order_number", "business_date", "table_code", "placed_at", "order_status", "bill_total", "paid_amount", "balance_due", "source"])
    for cell in ws2[1]:
        cell.font = bold
    for o in orders:
        t = tables.get(o.table_id)
        b = bill_by_order.get(o.id)
        ws2.append([
            o.id,
            o.order_number,
            o.business_date.isoformat(),
            t.code if t else "",
            o.created_at.isoformat(),
            o.derived_status.value,
            float(to_decimal(b.total_amount if b else o.total_amount)),
            float(to_decimal(b.paid_amount)) if b else 0.0,
            float(to_decimal(b.balance_due if b else o.total_amount)),
            o.source.value,
        ])

    # 3. Payments
    ws3 = wb.create_sheet("Payments")
    ws3.append(["payment_id", "bill_number", "method", "status", "amount", "provider", "reference_code", "verified_at"])
    for cell in ws3[1]:
        cell.font = bold
    for b in bills:
        for p in b.payments:
            ws3.append([
                p.id,
                b.bill_number,
                p.method.value,
                p.status.value,
                float(to_decimal(p.amount)),
                p.provider,
                p.reference_code or "",
                p.verified_at.isoformat() if p.verified_at else "",
            ])

    # 4. Table_Utilisation
    ws4 = wb.create_sheet("Table_Utilisation")
    ws4.append(["session_id", "table_code", "status", "occupancy_source", "occupied_from", "cleared_at", "duration_minutes"])
    for cell in ws4[1]:
        cell.font = bold
    for s in sessions.values():
        t = tables.get(s.table_id)
        ws4.append([
            s.id,
            t.code if t else "",
            s.status.value,
            s.occupancy_source.value,
            s.occupied_from.isoformat() if s.occupied_from else "",
            s.cleared_at.isoformat() if s.cleared_at else "",
            _minutes_between(s.occupied_from, s.cleared_at) or "",
        ])

    # 5. Item_Performance
    ws5 = wb.create_sheet("Item_Performance")
    ws5.append(["item_name", "category", "quantity_sold", "order_count", "sales_total"])
    for cell in ws5[1]:
        cell.font = bold
    perf: dict[tuple[str, str], dict] = {}
    for o in orders:
        for it in o.items:
            key = (it.item_name_snapshot, it.category_name_snapshot)
            d = perf.setdefault(key, {"qty": 0, "orders": set(), "sales": 0.0})
            d["qty"] += it.quantity
            d["orders"].add(o.id)
            d["sales"] += float(to_decimal(it.line_total))
    for (name, cat), d in sorted(perf.items(), key=lambda kv: kv[1]["sales"], reverse=True):
        ws5.append([name, cat, d["qty"], len(d["orders"]), round(d["sales"], 2)])

    # 6. Data_Dictionary
    ws6 = wb.create_sheet("Data_Dictionary")
    ws6.append(["field", "type", "description"])
    for cell in ws6[1]:
        cell.font = bold
    for row in DATA_DICTIONARY_ROWS:
        ws6.append(list(row))
    ws6.append([])
    ws6.append(["exported_at_utc", datetime.now(timezone.utc).isoformat(), f"Filters: start={start_date}, end={end_date}, table={table_code or 'ALL'}"])

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
