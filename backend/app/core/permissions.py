from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import verify_access_token
from app.db.models import StaffRole, StaffSession, StaffUser
from app.db.session import get_db


@dataclass(frozen=True)
class CurrentStaff:
    id: str
    name: str
    email: str
    role: StaffRole
    session_id: str | None = None


def get_current_staff(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> CurrentStaff:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError(401, "UNAUTHORIZED", "Missing or invalid Authorization header.")

    token = authorization.split(" ", 1)[1].strip()
    claims = verify_access_token(token)

    sub = claims.get("sub")
    if not sub:
        raise AppError(401, "INVALID_TOKEN", "Token subject is missing.")

    # Match either Cognito sub or local staff_user id
    user = db.query(StaffUser).filter(
        (StaffUser.id == sub) | (StaffUser.cognito_sub == sub)
    ).first()
    if not user or not user.is_active:
        raise AppError(401, "UNAUTHORIZED", "Staff account is inactive or not found.")

    session_id = claims.get("sid")
    if session_id:
        sess = db.query(StaffSession).filter(StaffSession.id == session_id).first()
        if not sess or sess.revoked_at is not None:
            raise AppError(401, "SESSION_REVOKED", "Session has been revoked.")

    return CurrentStaff(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        session_id=session_id,
    )


def require_roles(*allowed: StaffRole) -> Callable[..., CurrentStaff]:
    """Backend RBAC dependency — never rely on UI hiding alone."""

    def _checker(staff: CurrentStaff = Depends(get_current_staff)) -> CurrentStaff:
        if staff.role not in allowed:
            raise AppError(
                403,
                "FORBIDDEN",
                "You do not have permission to access this resource.",
            )
        return staff

    return _checker


require_owner = require_roles(StaffRole.OWNER)
require_manager_or_owner = require_roles(StaffRole.OWNER, StaffRole.MANAGER)
require_kitchen_or_owner = require_roles(StaffRole.OWNER, StaffRole.KITCHEN)
require_any_staff = require_roles(StaffRole.OWNER, StaffRole.MANAGER, StaffRole.KITCHEN)
