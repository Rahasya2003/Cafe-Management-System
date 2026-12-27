from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.permissions import (
    CurrentStaff,
    get_current_staff,
    require_manager_or_owner,
    require_owner,
)
from app.db.models import AuditLog, CafeTable, StaffRole, StaffUser
from app.db.session import get_db
from app.modules.analytics.router import router as analytics_router
from app.modules.billing_payments.router import router as billing_router
from app.modules.exports.router import router as exports_router
from app.modules.kitchen.router import router as kitchen_router
from app.modules.menu.router import router as menu_admin_router
from app.modules.orders.router import router as orders_router
from app.modules.menu.service import get_public_menu_categories
from app.modules.settings.service import (
    CafeSettingsOut,
    CafeSettingsUpdate,
    get_or_create_settings,
    update_settings,
)
from app.modules.staff.service import (
    EmailLoginRequest,
    LoginResponse,
    PinLoginRequest,
    StaffUserOut,
    create_staff_user,
    login_with_email,
    login_with_kitchen_pin,
    revoke_session,
)
from app.modules.tables_qr.service import (
    TableCreate,
    TableOut,
    TableUpdate,
    build_qr_png_bytes,
    build_qr_url,
    create_table,
    get_qr_sheet,
    list_tables,
    mark_table_occupied,
    clear_table_session,
    resolve_active_table_by_token,
    rotate_table_qr,
    serialize_table,
)
from app.core.security import decrypt_qr_token

router = APIRouter()
router.include_router(menu_admin_router)
router.include_router(orders_router)
router.include_router(kitchen_router)
router.include_router(billing_router)
router.include_router(analytics_router)
router.include_router(exports_router)


@router.get("/health", tags=["health"])
def health_check(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    settings = get_settings()
    return {
        "status": "ok",
        "database": "connected",
        "environment": settings.environment,
        "version": settings.app_version,
        "modes": {
            "auth": settings.auth_mode,
            "storage": settings.storage_mode,
            "realtime": settings.realtime_mode,
            "payments": settings.payments_mode,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# --- Auth ---
@router.post("/auth/login", response_model=LoginResponse, tags=["auth"])
def auth_login(payload: EmailLoginRequest, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else None
    return login_with_email(db, payload, ip_address=ip)


@router.post("/auth/pin", response_model=LoginResponse, tags=["auth"])
def auth_kitchen_pin(payload: PinLoginRequest, db: Session = Depends(get_db)):
    return login_with_kitchen_pin(db, payload)


@router.post("/auth/logout", tags=["auth"])
def auth_logout(staff: CurrentStaff = Depends(get_current_staff), db: Session = Depends(get_db)):
    revoke_session(db, staff.session_id)
    return {"ok": True}


@router.get("/auth/me", response_model=StaffUserOut, tags=["auth"])
def auth_me(staff: CurrentStaff = Depends(get_current_staff)):
    return StaffUserOut(
        id=staff.id, name=staff.name, email=staff.email, role=staff.role, is_active=True
    )


# --- Owner-only Staff Management ---
class StaffCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: StaffRole
    password: str | None = Field(default=None, min_length=8, max_length=200)
    pin: str | None = Field(default=None, pattern=r"^\d{4,8}$")


@router.get("/staff", response_model=list[StaffUserOut], tags=["staff"])
def staff_list(
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    users = db.query(StaffUser).order_by(StaffUser.created_at).all()
    return [
        StaffUserOut(id=u.id, name=u.name, email=u.email, role=u.role, is_active=u.is_active)
        for u in users
    ]


@router.post("/staff", response_model=StaffUserOut, status_code=201, tags=["staff"])
def staff_create(
    payload: StaffCreateRequest,
    actor: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    user = create_staff_user(
        db,
        name=payload.name,
        email=payload.email,
        role=payload.role,
        password=payload.password,
        pin=payload.pin,
        actor_id=actor.id,
        actor_role=actor.role.value,
    )
    return StaffUserOut(
        id=user.id, name=user.name, email=user.email, role=user.role, is_active=user.is_active
    )


# --- Cafe Settings (Owner) ---
@router.get("/settings", response_model=CafeSettingsOut, tags=["settings"])
def settings_get(
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return get_or_create_settings(db)


@router.patch("/settings", response_model=CafeSettingsOut, tags=["settings"])
def settings_patch(
    payload: CafeSettingsUpdate,
    actor: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return update_settings(db, payload, actor_id=actor.id, actor_role=actor.role.value)


# --- Tables & QR ---
@router.get("/tables", response_model=list[TableOut], tags=["tables"])
def tables_list(
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return list_tables(db, include_qr_url=(actor.role == StaffRole.OWNER))


@router.get("/tables/qr-sheet", tags=["tables"])
def tables_qr_sheet(
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return get_qr_sheet(db)


@router.get("/tables/{table_id}/qr.png", tags=["tables"])
def table_qr_png(
    table_id: str,
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    table = db.query(CafeTable).filter(CafeTable.id == table_id).first()
    if not table:
        from app.core.errors import AppError

        raise AppError(404, "TABLE_NOT_FOUND", "Table not found.")
    raw_token = decrypt_qr_token(table.qr_token_encrypted)
    png_bytes = build_qr_png_bytes(build_qr_url(raw_token))
    return Response(content=png_bytes, media_type="image/png")


@router.post("/tables", response_model=TableOut, status_code=201, tags=["tables"])
def tables_create(
    payload: TableCreate,
    actor: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    table = create_table(db, payload, actor_id=actor.id, actor_role=actor.role.value)
    return serialize_table(table, include_qr_url=True)


@router.patch("/tables/{table_id}", response_model=TableOut, tags=["tables"])
def tables_update(
    table_id: str,
    payload: TableUpdate,
    actor: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    table = db.query(CafeTable).filter(CafeTable.id == table_id).first()
    if not table:
        from app.core.errors import AppError

        raise AppError(404, "TABLE_NOT_FOUND", "Table not found.")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(table, key, val)
    db.commit()
    db.refresh(table)
    return serialize_table(table, include_qr_url=True)


@router.post("/tables/{table_id}/rotate-qr", response_model=TableOut, tags=["tables"])
def tables_rotate_qr(
    table_id: str,
    actor: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    table = rotate_table_qr(db, table_id, actor_id=actor.id, actor_role=actor.role.value)
    return serialize_table(table, include_qr_url=True)


class OccupyRequest(BaseModel):
    notes: str | None = Field(default=None, max_length=255)


@router.post("/tables/{table_id}/occupy", tags=["tables"])
def tables_occupy(
    table_id: str,
    payload: OccupyRequest,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    session = mark_table_occupied(
        db, table_id, actor_id=actor.id, actor_role=actor.role.value, notes=payload.notes
    )
    return {
        "session_id": session.id,
        "table_id": session.table_id,
        "status": session.status.value,
        "occupied_from": session.occupied_from.isoformat() if session.occupied_from else None,
    }


@router.post("/tables/{table_id}/clear", tags=["tables"])
def tables_clear(
    table_id: str,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    session = clear_table_session(db, table_id, actor_id=actor.id, actor_role=actor.role.value)
    return {
        "session_id": session.id,
        "table_id": session.table_id,
        "status": session.status.value,
        "cleared_at": session.cleared_at.isoformat() if session.cleared_at else None,
    }


# --- Public QR Token Validation Preview (no login, table-scoped only) ---
@router.get("/menu/{token}", tags=["public-menu"])
def public_menu_resolve(token: str, db: Session = Depends(get_db)):
    table = resolve_active_table_by_token(db, token)
    settings = get_or_create_settings(db)
    return {
        "table": {"code": table.code, "label": table.label, "area": table.area},
        "cafe": {
            "name": settings.cafe_name,
            "currency": settings.currency,
            "tax_mode": settings.tax_mode.value,
            "service_charge_bps": settings.service_charge_bps,
            "upi_mode": settings.upi_mode.value,
        },
        "categories": [c.model_dump(mode="json") for c in get_public_menu_categories(db)],
    }


# --- Owner-only Audit Logs ---
@router.get("/audit-logs", tags=["audit"])
def audit_list(
    limit: int = 100,
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    capped = min(max(limit, 1), 500)
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(capped).all()
    return [
        {
            "id": r.id,
            "actor_role": r.actor_role,
            "action": r.action,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "reason": r.reason,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
