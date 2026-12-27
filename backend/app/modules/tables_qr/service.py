from __future__ import annotations

from datetime import datetime, timezone
import base64
import io

import qrcode
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import decrypt_qr_token, encrypt_qr_token, generate_qr_token, sha256_hex
from app.db.models import CafeTable, OccupancySource, TableSession, TableSessionStatus
from app.modules.audit.service import record_audit_log


class TableOut(BaseModel):
    id: str
    code: str
    label: str
    area: str
    capacity: int
    sort_order: int
    is_active: bool
    qr_version: int
    qr_token_prefix: str
    qr_url: str | None = None
    open_session_id: str | None = None
    occupied_from: datetime | None = None
    occupancy_status: str = "AVAILABLE"


class TableCreate(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    label: str = Field(min_length=1, max_length=80)
    area: str = Field(default="Main Floor", max_length=80)
    capacity: int = Field(default=4, ge=1, le=20)
    sort_order: int = 0


class TableUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    area: str | None = Field(default=None, max_length=80)
    capacity: int | None = Field(default=None, ge=1, le=20)
    sort_order: int | None = None
    is_active: bool | None = None


def build_qr_url(raw_token: str) -> str:
    base = get_settings().frontend_base_url.rstrip("/")
    return f"{base}/menu/{raw_token}"


def build_qr_png_bytes(url: str) -> bytes:
    """Generate a high-contrast, print-ready PNG QR code for a table menu URL."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#2c1e16", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def get_qr_sheet(db: Session) -> list[dict]:
    """Return printable QR card payloads for all active tables."""
    tables = (
        db.query(CafeTable)
        .filter(CafeTable.is_active.is_(True))
        .order_by(CafeTable.sort_order, CafeTable.code)
        .all()
    )
    sheet: list[dict] = []
    for t in tables:
        raw_token = decrypt_qr_token(t.qr_token_encrypted)
        url = build_qr_url(raw_token)
        png_bytes = build_qr_png_bytes(url)
        data_url = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
        sheet.append(
            {
                "id": t.id,
                "code": t.code,
                "label": t.label,
                "area": t.area,
                "qr_version": t.qr_version,
                "qr_url": url,
                "qr_data_url": data_url,
            }
        )
    return sheet


def serialize_table(
    table: CafeTable,
    *,
    include_qr_url: bool = False,
    open_session: TableSession | None = None,
) -> TableOut:
    qr_url = None
    if include_qr_url:
        raw_token = decrypt_qr_token(table.qr_token_encrypted)
        qr_url = build_qr_url(raw_token)
    return TableOut(
        id=table.id,
        code=table.code,
        label=table.label,
        area=table.area,
        capacity=table.capacity,
        sort_order=table.sort_order,
        is_active=table.is_active,
        qr_version=table.qr_version,
        qr_token_prefix=table.qr_token_prefix,
        qr_url=qr_url,
        open_session_id=open_session.id if open_session else None,
        occupied_from=open_session.occupied_from if open_session else None,
        occupancy_status="OCCUPIED" if open_session else "AVAILABLE",
    )


def list_tables(db: Session, *, include_qr_url: bool = False) -> list[TableOut]:
    tables = db.query(CafeTable).order_by(CafeTable.sort_order, CafeTable.code).all()
    open_sessions = (
        db.query(TableSession)
        .filter(TableSession.status == TableSessionStatus.OPEN)
        .all()
    )
    by_table = {s.table_id: s for s in open_sessions}
    return [
        serialize_table(t, include_qr_url=include_qr_url, open_session=by_table.get(t.id))
        for t in tables
    ]


def create_table(db: Session, data: TableCreate, *, actor_id: str, actor_role: str) -> CafeTable:
    raw_token = generate_qr_token()
    table = CafeTable(
        code=data.code.strip().upper(),
        label=data.label.strip(),
        area=data.area.strip(),
        capacity=data.capacity,
        sort_order=data.sort_order,
        qr_token_hash=sha256_hex(raw_token),
        qr_token_encrypted=encrypt_qr_token(raw_token),
        qr_token_prefix=raw_token[:6],
        qr_version=1,
        is_active=True,
    )
    db.add(table)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "TABLE_CODE_EXISTS", f"Table code {data.code} already exists.") from exc

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="TABLE_CREATED",
        entity_type="tables",
        entity_id=table.id,
        new_values={"code": table.code, "label": table.label, "area": table.area},
    )
    db.commit()
    db.refresh(table)
    return table


def rotate_table_qr(db: Session, table_id: str, *, actor_id: str, actor_role: str) -> CafeTable:
    table = db.query(CafeTable).filter(CafeTable.id == table_id).first()
    if not table:
        raise AppError(404, "TABLE_NOT_FOUND", "Table not found.")

    old_version = table.qr_version
    raw_token = generate_qr_token()
    table.qr_token_hash = sha256_hex(raw_token)
    table.qr_token_encrypted = encrypt_qr_token(raw_token)
    table.qr_token_prefix = raw_token[:6]
    table.qr_version = old_version + 1

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="TABLE_QR_ROTATED",
        entity_type="tables",
        entity_id=table.id,
        old_values={"qr_version": old_version},
        new_values={"qr_version": table.qr_version},
    )
    db.commit()
    db.refresh(table)
    return table


def resolve_active_table_by_token(db: Session, raw_token: str) -> CafeTable:
    """Resolve an opaque permanent QR URL token to a single active table."""
    if not raw_token or len(raw_token) < 16:
        raise AppError(404, "INVALID_QR_TOKEN", "Invalid or inactive table QR code.")
    token_hash = sha256_hex(raw_token)
    table = (
        db.query(CafeTable)
        .filter(CafeTable.qr_token_hash == token_hash, CafeTable.is_active.is_(True))
        .first()
    )
    if not table:
        raise AppError(404, "INVALID_QR_TOKEN", "This table QR code is invalid or deactivated.")
    return table


def mark_table_occupied(db: Session, table_id: str, *, actor_id: str, actor_role: str, notes: str | None = None) -> TableSession:
    """Explicit manual start of table occupancy session (locked decision A5)."""
    table = db.query(CafeTable).filter(CafeTable.id == table_id, CafeTable.is_active.is_(True)).first()
    if not table:
        raise AppError(404, "TABLE_NOT_FOUND", "Active table not found.")

    session = TableSession(
        table_id=table.id,
        status=TableSessionStatus.OPEN,
        occupancy_source=OccupancySource.MANUAL,
        occupied_from=datetime.now(timezone.utc),
        occupied_by_id=actor_id,
        notes=notes,
    )
    db.add(session)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "TABLE_ALREADY_OCCUPIED", f"{table.code} already has an open session.") from exc

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="TABLE_OCCUPIED",
        entity_type="table_sessions",
        entity_id=session.id,
        new_values={"table_code": table.code, "occupied_from": session.occupied_from.isoformat() if session.occupied_from else None},
    )
    db.commit()
    db.refresh(session)
    return session


def clear_table_session(db: Session, table_id: str, *, actor_id: str, actor_role: str) -> TableSession:
    """Authorised manual clearing of an open table session (locked decision A5)."""
    session = (
        db.query(TableSession)
        .filter(TableSession.table_id == table_id, TableSession.status == TableSessionStatus.OPEN)
        .first()
    )
    if not session:
        raise AppError(404, "NO_OPEN_SESSION", "This table is not currently marked occupied.")

    session.status = TableSessionStatus.CLOSED
    session.cleared_at = datetime.now(timezone.utc)
    session.cleared_by_id = actor_id

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="TABLE_CLEARED",
        entity_type="table_sessions",
        entity_id=session.id,
        new_values={"cleared_at": session.cleared_at.isoformat()},
    )
    db.commit()
    db.refresh(session)
    return session
