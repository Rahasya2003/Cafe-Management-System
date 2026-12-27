from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Computed,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utcnow


def new_id() -> str:
    return uuid.uuid4().hex


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class StaffRole(str, enum.Enum):
    OWNER = "OWNER"
    MANAGER = "MANAGER"
    KITCHEN = "KITCHEN"


class TaxMode(str, enum.Enum):
    INCLUSIVE = "INCLUSIVE"
    EXCLUSIVE = "EXCLUSIVE"


class UpiMode(str, enum.Enum):
    GATEWAY = "GATEWAY"
    STATIC_QR = "STATIC_QR"
    DISABLED = "DISABLED"


class OrderNumberResetPolicy(str, enum.Enum):
    DAILY = "DAILY"
    NEVER = "NEVER"


class TableSessionStatus(str, enum.Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class OccupancySource(str, enum.Enum):
    MANUAL = "MANUAL"
    UNSTARTED = "UNSTARTED"


class ModifierSelectionType(str, enum.Enum):
    SINGLE = "SINGLE"
    MULTIPLE = "MULTIPLE"


class OrderSource(str, enum.Enum):
    CUSTOMER_QR = "CUSTOMER_QR"
    MANAGER_MANUAL = "MANAGER_MANUAL"


class DerivedOrderStatus(str, enum.Enum):
    NEW = "NEW"
    IN_PROGRESS = "IN_PROGRESS"
    PARTIALLY_DELIVERED = "PARTIALLY_DELIVERED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class OrderItemStatus(str, enum.Enum):
    NEW = "NEW"
    IN_PROGRESS = "IN_PROGRESS"
    READY = "READY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class OrderItemSource(str, enum.Enum):
    CUSTOMER_QR = "CUSTOMER_QR"
    MANAGER_ADDITION = "MANAGER_ADDITION"


class BillType(str, enum.Enum):
    PRIMARY = "PRIMARY"
    ADDITIONAL_CHARGE = "ADDITIONAL_CHARGE"


class PaymentMethod(str, enum.Enum):
    UPI_QR = "UPI_QR"
    CASH = "CASH"


class PaymentStatus(str, enum.Enum):
    UNPAID = "UNPAID"
    PENDING = "PENDING"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"
    VOID = "VOID"


# ---------------------------------------------------------------------------
# Staff & Auth
# ---------------------------------------------------------------------------


class StaffUser(Base):
    __tablename__ = "staff_users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    cognito_sub: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pin_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[StaffRole] = mapped_column(Enum(StaffRole), nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class StaffSession(Base):
    __tablename__ = "staff_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    staff_user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# Cafe Settings (single cafe)
# ---------------------------------------------------------------------------


class CafeSettings(Base):
    __tablename__ = "cafe_settings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default="default")
    cafe_name: Mapped[str] = mapped_column(String(160), nullable=False, default="Roasted Bean Cafe")
    address: Mapped[str] = mapped_column(String(300), nullable=False, default="14 Church Street, Bengaluru")
    phone: Mapped[str] = mapped_column(String(32), nullable=False, default="+918012345678")
    gstin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    # Default opening hours JSON (08:00 - 23:00 daily; documented for table utilisation)
    opening_hours_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    business_day_cutoff_hour: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    order_number_reset_policy: Mapped[OrderNumberResetPolicy] = mapped_column(
        Enum(OrderNumberResetPolicy), nullable=False, default=OrderNumberResetPolicy.DAILY
    )
    tax_mode: Mapped[TaxMode] = mapped_column(Enum(TaxMode), nullable=False, default=TaxMode.INCLUSIVE)
    default_tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=500)  # 5% GST
    service_charge_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0% default
    upi_mode: Mapped[UpiMode] = mapped_column(Enum(UpiMode), nullable=False, default=UpiMode.DISABLED)
    upi_vpa: Mapped[str | None] = mapped_column(String(120), nullable=True)
    upi_payee_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    receipt_footer: Mapped[str] = mapped_column(
        String(300), nullable=False, default="Thank you for visiting Roasted Bean Cafe!"
    )
    feature_flags_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


# ---------------------------------------------------------------------------
# Tables, QR Tokens & Manual Occupancy Sessions
# ---------------------------------------------------------------------------


class CafeTable(Base):
    __tablename__ = "tables"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)  # T-01..T-10
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    area: Mapped[str] = mapped_column(String(80), nullable=False, default="Main Floor")
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # SHA-256 hash used for fast O(1) lookup without exposing plaintext tokens
    qr_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # Encrypted copy so Owner can view/reprint permanent QR codes cleanly
    qr_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    qr_token_prefix: Mapped[str] = mapped_column(String(12), nullable=False)
    qr_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    sessions: Mapped[list[TableSession]] = relationship(back_populates="table")


class TableSession(Base):
    """
    Manual table occupancy session (locked decision A5).
    `open_table_id` generated column + UNIQUE enforces at most one OPEN session per table in MySQL 8.
    """

    __tablename__ = "table_sessions"
    __table_args__ = (
        UniqueConstraint("open_table_id", name="uq_one_open_session_per_table"),
        Index("ix_table_sessions_table_status", "table_id", "status"),
        Index("ix_table_sessions_occupied_from", "occupied_from"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    table_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tables.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[TableSessionStatus] = mapped_column(
        Enum(TableSessionStatus), nullable=False, default=TableSessionStatus.OPEN
    )
    open_table_id: Mapped[str | None] = mapped_column(
        String(32),
        Computed("CASE WHEN status = 'OPEN' THEN table_id ELSE NULL END", persisted=True),
        nullable=True,
    )
    occupancy_source: Mapped[OccupancySource] = mapped_column(
        Enum(OccupancySource), nullable=False, default=OccupancySource.MANUAL
    )
    occupied_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    occupied_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cleared_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    table: Mapped[CafeTable] = relationship(back_populates="sessions")


# ---------------------------------------------------------------------------
# File Metadata & Menu
# ---------------------------------------------------------------------------


class FileMetadata(Base):
    __tablename__ = "file_metadata"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MenuCategory(Base):
    __tablename__ = "menu_categories"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    items: Mapped[list[MenuItem]] = relationship(back_populates="category")


class MenuItem(Base):
    __tablename__ = "menu_items"
    __table_args__ = (Index("ix_menu_items_cat_avail", "category_id", "is_available", "is_hidden"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    category_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("menu_categories.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)  # tax-inclusive default
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    image_file_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("file_metadata.id", ondelete="SET NULL"), nullable=True
    )
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    prep_notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_veg: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    category: Mapped[MenuCategory] = relationship(back_populates="items")
    modifier_groups: Mapped[list[MenuModifierGroup]] = relationship(
        back_populates="menu_item", cascade="all, delete-orphan"
    )


class MenuModifierGroup(Base):
    __tablename__ = "menu_modifier_groups"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    menu_item_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("menu_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    selection_type: Mapped[ModifierSelectionType] = mapped_column(
        Enum(ModifierSelectionType), nullable=False, default=ModifierSelectionType.MULTIPLE
    )
    is_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    min_select: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_select: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    menu_item: Mapped[MenuItem] = relationship(back_populates="modifier_groups")
    modifiers: Mapped[list[MenuModifier]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )


class MenuModifier(Base):
    __tablename__ = "menu_modifiers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    modifier_group_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("menu_modifier_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    price_delta: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    group: Mapped[MenuModifierGroup] = relationship(back_populates="modifiers")


# ---------------------------------------------------------------------------
# Atomic Order Sequence Counters (per business day)
# ---------------------------------------------------------------------------


class SequenceCounter(Base):
    __tablename__ = "sequence_counters"

    business_date: Mapped[date] = mapped_column(Date, primary_key=True)
    last_order_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_bill_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


# ---------------------------------------------------------------------------
# Orders, Amendments, Items & Events
# ---------------------------------------------------------------------------


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("business_date", "order_number", name="uq_order_business_date_number"),
        Index("ix_orders_status_created", "derived_status", "created_at"),
        Index("ix_orders_table_created", "table_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    order_number: Mapped[int] = mapped_column(Integer, nullable=False)
    table_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("tables.id", ondelete="RESTRICT"), nullable=False
    )
    table_session_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("table_sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source: Mapped[OrderSource] = mapped_column(Enum(OrderSource), nullable=False, default=OrderSource.CUSTOMER_QR)
    derived_status: Mapped[DerivedOrderStatus] = mapped_column(
        Enum(DerivedOrderStatus), nullable=False, default=DerivedOrderStatus.NEW
    )
    payment_method_choice: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    guest_view_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    service_charge: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    first_kitchen_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fully_delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    items: Mapped[list[OrderItem]] = relationship(back_populates="order", cascade="all, delete-orphan")
    amendments: Mapped[list[OrderAmendment]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )


class OrderAmendment(Base):
    """Linked extra kitchen ticket for manager-added items (keeps original #00X)."""

    __tablename__ = "order_amendments"
    __table_args__ = (UniqueConstraint("order_id", "amendment_seq", name="uq_order_amendment_seq"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    order_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    amendment_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_by_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    order: Mapped[Order] = relationship(back_populates="amendments")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (Index("ix_order_items_order_status", "order_id", "status"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    order_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False
    )
    amendment_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("order_amendments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    menu_item_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("menu_items.id", ondelete="SET NULL"), nullable=True
    )
    item_name_snapshot: Mapped[str] = mapped_column(String(140), nullable=False)
    category_name_snapshot: Mapped[str] = mapped_column(String(100), nullable=False)
    unit_price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    modifiers_snapshot_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    tax_rate_bps_snapshot: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_tax: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    source: Mapped[OrderItemSource] = mapped_column(
        Enum(OrderItemSource), nullable=False, default=OrderItemSource.CUSTOMER_QR
    )
    amendment_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[OrderItemStatus] = mapped_column(
        Enum(OrderItemStatus), nullable=False, default=OrderItemStatus.NEW
    )
    in_progress_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    order: Mapped[Order] = relationship(back_populates="items")


class OrderEvent(Base):
    __tablename__ = "order_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    order_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    actor_role: Mapped[str] = mapped_column(String(24), nullable=False, default="SYSTEM")
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    old_value_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_value_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class OrderItemEvent(Base):
    __tablename__ = "order_item_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    order_item_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("order_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[OrderItemStatus | None] = mapped_column(Enum(OrderItemStatus), nullable=True)
    to_status: Mapped[OrderItemStatus] = mapped_column(Enum(OrderItemStatus), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# Bills, Payments & Webhooks
# ---------------------------------------------------------------------------


class Bill(Base):
    __tablename__ = "bills"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    bill_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    order_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    bill_type: Mapped[BillType] = mapped_column(Enum(BillType), nullable=False, default=BillType.PRIMARY)
    subtotal_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    cgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    sgst_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    service_charge: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    balance_due: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus), nullable=False, default=PaymentStatus.UNPAID, index=True
    )
    reopened_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    reopened_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    payments: Mapped[list[Payment]] = relationship(back_populates="bill")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    bill_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("bills.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod), nullable=False)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus), nullable=False, default=PaymentStatus.PENDING, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="MANUAL")
    provider_order_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    reference_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    recorded_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    bill: Mapped[Bill] = relationship(back_populates="payments")


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_id", name="uq_webhook_provider_event"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    event_id: Mapped[str] = mapped_column(String(160), nullable=False)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# Audit Trail
# ---------------------------------------------------------------------------


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_entity_created", "entity_type", "entity_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    actor_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    actor_role: Mapped[str] = mapped_column(String(24), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    old_values_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    new_values_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
