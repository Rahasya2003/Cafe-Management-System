from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from itertools import combinations
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session, selectinload

from app.core.money import ZERO, to_decimal
from app.db.models import (
    Bill,
    BillType,
    CafeTable,
    DerivedOrderStatus,
    MenuItem,
    Order,
    OrderItemStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    TableSession,
)
from app.modules.settings.service import get_or_create_settings


def _resolve_date_bounds(
    preset: str,
    start_date: date | None,
    end_date: date | None,
    tz_name: str,
) -> tuple[date, date]:
    tz = ZoneInfo(tz_name)
    today = datetime.now(tz).date()
    if preset == "today":
        return today, today
    if preset == "yesterday":
        y = today - timedelta(days=1)
        return y, y
    if preset == "7d":
        return today - timedelta(days=6), today
    if preset == "30d":
        return today - timedelta(days=29), today
    if start_date and end_date:
        return start_date, end_date
    return today - timedelta(days=6), today


def _minutes_between(start: datetime | None, end: datetime | None) -> float | None:
    if not start or not end:
        return None
    s = start if start.tzinfo else start.replace(tzinfo=timezone.utc)
    e = end if end.tzinfo else end.replace(tzinfo=timezone.utc)
    return round(max(0.0, (e - s).total_seconds() / 60.0), 2)


def get_owner_analytics(
    db: Session,
    *,
    preset: str = "7d",
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
    category: str | None = None,
    payment_method: str | None = None,
    payment_status: str | None = None,
) -> dict:
    """
    Owner-only analytics engine — computes live metrics directly from MySQL.
    Never fabricates missing occupancy timestamps; marks estimates explicitly.
    """
    settings = get_or_create_settings(db)
    tz = ZoneInfo(settings.timezone)
    d_from, d_to = _resolve_date_bounds(preset, start_date, end_date, settings.timezone)

    orders_q = (
        db.query(Order)
        .options(selectinload(Order.items), selectinload(Order.amendments))
        .filter(Order.business_date >= d_from, Order.business_date <= d_to)
    )
    tables = {t.id: t for t in db.query(CafeTable).all()}
    if table_code:
        match_ids = [tid for tid, t in tables.items() if t.code == table_code.upper()]
        orders_q = orders_q.filter(Order.table_id.in_(match_ids or ["__none__"]))
    if payment_method:
        orders_q = orders_q.filter(Order.payment_method_choice == PaymentMethod(payment_method))

    orders = orders_q.all()
    order_ids = [o.id for o in orders]
    bills = (
        db.query(Bill).filter(Bill.order_id.in_(order_ids), Bill.bill_type == BillType.PRIMARY).all()
        if order_ids
        else []
    )
    bill_by_order = {b.order_id: b for b in bills}

    if payment_status:
        orders = [
            o for o in orders if (bill_by_order.get(o.id) and bill_by_order[o.id].payment_status.value == payment_status)
        ]

    # KPI totals
    gross_sales = ZERO
    discounts = ZERO
    paid_amount = ZERO
    unpaid_amount = ZERO
    cash_total = ZERO
    upi_total = ZERO
    paid_orders_count = 0
    cancelled_orders = 0

    item_stats: dict[str, dict] = {}
    cat_stats: dict[str, dict] = {}
    pair_counter: Counter[tuple[str, str]] = Counter()
    hour_counter: Counter[int] = Counter()
    dow_counter: Counter[str] = Counter()
    status_counter: Counter[str] = Counter()
    first_action_mins: list[float] = []
    ready_mins: list[float] = []
    delivered_mins: list[float] = []
    untracked_occupancy_orders = 0

    now_utc = datetime.now(timezone.utc)
    overdue_count = 0

    for o in orders:
        b = bill_by_order.get(o.id)
        status_counter[o.derived_status.value] += 1
        if o.derived_status == DerivedOrderStatus.CANCELLED:
            cancelled_orders += 1

        if o.table_session_id is None:
            untracked_occupancy_orders += 1

        order_total = to_decimal(b.total_amount if b else o.total_amount)
        order_disc = to_decimal(b.discount_amount if b else o.discount_amount)
        order_paid = to_decimal(b.paid_amount) if b else ZERO
        order_bal = to_decimal(b.balance_due if b else o.total_amount)

        if o.derived_status != DerivedOrderStatus.CANCELLED:
            gross_sales += order_total + order_disc
            discounts += order_disc
            paid_amount += order_paid
            unpaid_amount += order_bal
            if o.payment_method_choice == PaymentMethod.CASH:
                cash_total += order_total
            else:
                upi_total += order_total

        if b and b.payment_status == PaymentStatus.PAID:
            paid_orders_count += 1

        local_dt = (o.created_at if o.created_at.tzinfo else o.created_at.replace(tzinfo=timezone.utc)).astimezone(tz)
        hour_counter[local_dt.hour] += 1
        dow_counter[local_dt.strftime("%a")] += 1

        m_first = _minutes_between(o.created_at, o.first_kitchen_action_at)
        m_ready = _minutes_between(o.created_at, o.ready_at)
        m_del = _minutes_between(o.created_at, o.fully_delivered_at)
        if m_first is not None:
            first_action_mins.append(m_first)
        if m_ready is not None:
            ready_mins.append(m_ready)
        if m_del is not None:
            delivered_mins.append(m_del)

        if o.derived_status in {DerivedOrderStatus.NEW, DerivedOrderStatus.IN_PROGRESS, DerivedOrderStatus.PARTIALLY_DELIVERED}:
            age = _minutes_between(o.created_at, now_utc) or 0.0
            if age > 15.0:
                overdue_count += 1

        distinct_names: set[str] = set()
        for it in o.items:
            if it.status == OrderItemStatus.CANCELLED:
                continue
            if category and it.category_name_snapshot != category:
                continue
            distinct_names.add(it.item_name_snapshot)
            line_amt = to_decimal(it.line_total)
            st = item_stats.setdefault(
                it.item_name_snapshot,
                {"item_name": it.item_name_snapshot, "category": it.category_name_snapshot, "quantity": 0, "order_ids": set(), "sales": ZERO},
            )
            st["quantity"] += it.quantity
            st["order_ids"].add(o.id)
            st["sales"] += line_amt

            cs = cat_stats.setdefault(
                it.category_name_snapshot,
                {"category": it.category_name_snapshot, "quantity": 0, "order_ids": set(), "sales": ZERO},
            )
            cs["quantity"] += it.quantity
            cs["order_ids"].add(o.id)
            cs["sales"] += line_amt

        for a, b_name in combinations(sorted(distinct_names), 2):
            pair_counter[(a, b_name)] += 1

    refunded_total = ZERO
    if order_ids:
        bill_ids = [b.id for b in bills]
        if bill_ids:
            ref_rows = (
                db.query(Payment)
                .filter(Payment.bill_id.in_(bill_ids), Payment.status == PaymentStatus.REFUNDED)
                .all()
            )
            refunded_total = sum((to_decimal(p.amount) for p in ref_rows), ZERO)

    net_sales = max(ZERO, gross_sales - discounts - refunded_total)
    total_orders = len(orders)
    aov = (net_sales / Decimal(total_orders)).quantize(Decimal("0.01")) if total_orders > 0 else ZERO

    # Table Utilisation (documented 15h/day default = 900 min/day from opening_hours_json)
    days_count = max(1, (d_to - d_from).days + 1)
    available_minutes_per_table = days_count * 15 * 60
    start_utc = datetime.combine(d_from, time.min, tzinfo=tz).astimezone(timezone.utc)
    end_utc = datetime.combine(d_to, time.max, tzinfo=tz).astimezone(timezone.utc)
    sessions = (
        db.query(TableSession)
        .filter(TableSession.occupied_from.is_not(None), TableSession.occupied_from >= start_utc, TableSession.occupied_from <= end_utc)
        .all()
    )
    sales_by_table: dict[str, Decimal] = defaultdict(lambda: ZERO)
    orders_by_table: Counter[str] = Counter()
    for o in orders:
        if o.derived_status != DerivedOrderStatus.CANCELLED:
            orders_by_table[o.table_id] += 1
            sales_by_table[o.table_id] += to_decimal(o.total_amount)

    occ_by_table: dict[str, float] = defaultdict(float)
    turns_by_table: Counter[str] = Counter()
    ongoing_by_table: set[str] = set()
    for s in sessions:
        turns_by_table[s.table_id] += 1
        if s.cleared_at:
            occ_by_table[s.table_id] += _minutes_between(s.occupied_from, s.cleared_at) or 0.0
        else:
            ongoing_by_table.add(s.table_id)
            occ_by_table[s.table_id] += _minutes_between(s.occupied_from, now_utc) or 0.0

    table_utilisation = []
    for t in sorted(tables.values(), key=lambda x: (x.sort_order, x.code)):
        occ_min = round(occ_by_table.get(t.id, 0.0), 1)
        util_pct = round(min(100.0, (occ_min / available_minutes_per_table) * 100.0), 1) if available_minutes_per_table > 0 else 0.0
        table_utilisation.append(
            {
                "table_code": t.code,
                "table_label": t.label,
                "orders": orders_by_table.get(t.id, 0),
                "turns": turns_by_table.get(t.id, 0),
                "occupied_minutes": occ_min,
                "ongoing": t.id in ongoing_by_table,
                "utilisation_pct": util_pct,
                "is_estimate": untracked_occupancy_orders > 0 or occ_min == 0.0,
                "sales": float(sales_by_table.get(t.id, ZERO)),
            }
        )

    total_item_sales = sum((v["sales"] for v in item_stats.values()), ZERO)
    top_items = sorted(
        [
            {
                "item_name": v["item_name"],
                "category": v["category"],
                "quantity": v["quantity"],
                "order_count": len(v["order_ids"]),
                "sales": float(v["sales"]),
                "share_pct": round(float(v["sales"] / total_item_sales * 100), 1) if total_item_sales > ZERO else 0.0,
            }
            for v in item_stats.values()
        ],
        key=lambda x: x["sales"],
        reverse=True,
    )
    top_categories = sorted(
        [
            {
                "category": v["category"],
                "quantity": v["quantity"],
                "order_count": len(v["order_ids"]),
                "sales": float(v["sales"]),
                "share_pct": round(float(v["sales"] / total_item_sales * 100), 1) if total_item_sales > ZERO else 0.0,
            }
            for v in cat_stats.values()
        ],
        key=lambda x: x["sales"],
        reverse=True,
    )

    unavailable_items = [
        {"name": i.name, "is_hidden": i.is_hidden}
        for i in db.query(MenuItem).filter(MenuItem.archived_at.is_(None), MenuItem.is_available.is_(False)).all()
    ]

    return {
        "range": {"preset": preset, "start_date": d_from.isoformat(), "end_date": d_to.isoformat(), "timezone": settings.timezone},
        "kpis": {
            "gross_sales": float(gross_sales),
            "net_sales": float(net_sales),
            "total_orders": total_orders,
            "average_order_value": float(aov),
            "paid_amount": float(paid_amount),
            "unpaid_amount": float(unpaid_amount),
            "discounts": float(discounts),
            "refunds": float(refunded_total),
            "cash_total": float(cash_total),
            "upi_total": float(upi_total),
            "payment_completion_rate_pct": round((paid_orders_count / total_orders) * 100, 1) if total_orders > 0 else 0.0,
            "cancelled_orders": cancelled_orders,
            "overdue_orders": overdue_count,
        },
        "top_items": top_items,
        "top_categories": top_categories,
        "item_pairs": [
            {"item_a": a, "item_b": b_name, "count": cnt}
            for (a, b_name), cnt in pair_counter.most_common(10)
        ],
        "peak_hours": [{"hour": h, "orders": hour_counter.get(h, 0)} for h in range(24)],
        "peak_days": [{"day": d, "orders": dow_counter.get(d, 0)} for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]],
        "table_utilisation": table_utilisation,
        "utilisation_note": (
            f"{untracked_occupancy_orders} order(s) arrived before manual table occupy; utilisation is labeled as an estimate (never fabricated)."
            if untracked_occupancy_orders > 0
            else "Based on explicit manual occupied/cleared events against 15h/day opening window."
        ),
        "timings": {
            "avg_to_first_action_min": round(sum(first_action_mins) / len(first_action_mins), 2) if first_action_mins else None,
            "median_to_first_action_min": round(median(first_action_mins), 2) if first_action_mins else None,
            "avg_to_ready_min": round(sum(ready_mins) / len(ready_mins), 2) if ready_mins else None,
            "median_to_ready_min": round(median(ready_mins), 2) if ready_mins else None,
            "avg_to_delivered_min": round(sum(delivered_mins) / len(delivered_mins), 2) if delivered_mins else None,
            "median_to_delivered_min": round(median(delivered_mins), 2) if delivered_mins else None,
        },
        "status_distribution": dict(status_counter),
        "unavailable_items": unavailable_items,
        "metric_definitions": {
            "gross_sales": "Sum of bill totals + discounts excluding cancelled orders.",
            "net_sales": "Gross sales minus discounts and refunded payments.",
            "table_utilisation": "Occupied minutes (cleared_at - occupied_from, or now - occupied_from for ongoing) divided by opening minutes (default 900 min/day).",
            "minutes_to_first_kitchen_action": "Order first_kitchen_action_at minus order created_at in minutes.",
        },
    }
