from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import (
    create_local_access_token,
    hash_secret,
    sha256_hex,
    verify_secret,
)
from app.db.models import StaffRole, StaffSession, StaffUser
from app.modules.audit.service import record_audit_log

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


class EmailLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=1, max_length=200)


class PinLoginRequest(BaseModel):
    pin: str = Field(pattern=r"^\d{4,8}$")


class StaffUserOut(BaseModel):
    id: str
    name: str
    email: str
    role: StaffRole
    is_active: bool


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: StaffUserOut


def _issue_session_token(db: Session, user: StaffUser) -> LoginResponse:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.jwt_expire_minutes)

    session = StaffSession(
        staff_user_id=user.id,
        token_hash="",
        expires_at=expires_at,
    )
    db.add(session)
    db.flush()

    token = create_local_access_token(
        subject=user.id,
        role=user.role.value,
        email=user.email,
        session_id=session.id,
    )
    session.token_hash = sha256_hex(token)
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.commit()

    return LoginResponse(
        access_token=token,
        user=StaffUserOut(
            id=user.id,
            name=user.name,
            email=user.email,
            role=user.role,
            is_active=user.is_active,
        ),
    )


def login_with_email(db: Session, req: EmailLoginRequest, ip_address: str | None = None) -> LoginResponse:
    if get_settings().auth_mode == "cognito":
        raise AppError(
            400,
            "USE_COGNITO",
            "Local password login is disabled when AUTH_MODE=cognito. Sign in via Amazon Cognito.",
        )

    email = req.email.lower().strip()
    user = db.query(StaffUser).filter(StaffUser.email == email).first()
    if not user or not user.is_active or not user.password_hash:
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid email or password.")

    now = datetime.now(timezone.utc)
    if user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
        raise AppError(423, "ACCOUNT_LOCKED", "Account temporarily locked due to repeated failures.")

    if not verify_secret(req.password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            record_audit_log(
                db,
                actor_id=user.id,
                actor_role=user.role.value,
                action="AUTH_LOCKOUT",
                entity_type="staff_users",
                entity_id=user.id,
                reason=f"Locked after {MAX_FAILED_ATTEMPTS} failed login attempts",
                ip_address=ip_address,
            )
        db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid email or password.")

    return _issue_session_token(db, user)


def login_with_kitchen_pin(db: Session, req: PinLoginRequest) -> LoginResponse:
    if get_settings().auth_mode == "cognito":
        raise AppError(
            400,
            "USE_COGNITO",
            "Local PIN login is disabled when AUTH_MODE=cognito.",
        )

    now = datetime.now(timezone.utc)
    kitchen_users = (
        db.query(StaffUser)
        .filter(
            StaffUser.role == StaffRole.KITCHEN,
            StaffUser.is_active.is_(True),
            StaffUser.pin_hash.is_not(None),
        )
        .all()
    )

    matched: StaffUser | None = None
    for user in kitchen_users:
        if user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
            continue
        if user.pin_hash and verify_secret(req.pin, user.pin_hash):
            matched = user
            break

    if not matched:
        for user in kitchen_users:
            if user.locked_until and user.locked_until.replace(tzinfo=timezone.utc) > now:
                continue
            user.failed_attempts += 1
            if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
        db.commit()
        raise AppError(401, "INVALID_PIN", "Invalid kitchen PIN or account is locked.")

    return _issue_session_token(db, matched)


def revoke_session(db: Session, session_id: str | None) -> None:
    if not session_id:
        return
    sess = db.query(StaffSession).filter(StaffSession.id == session_id).first()
    if sess and sess.revoked_at is None:
        sess.revoked_at = datetime.now(timezone.utc)
        db.commit()


def create_staff_user(
    db: Session,
    *,
    name: str,
    email: str,
    role: StaffRole,
    password: str | None,
    pin: str | None,
    actor_id: str,
    actor_role: str,
) -> StaffUser:
    clean_email = email.lower().strip()
    existing = db.query(StaffUser).filter(StaffUser.email == clean_email).first()
    if existing:
        raise AppError(409, "EMAIL_EXISTS", "A staff account with this email already exists.")

    user = StaffUser(
        name=name.strip(),
        email=clean_email,
        role=role,
        password_hash=hash_secret(password) if password else None,
        pin_hash=hash_secret(pin) if pin else None,
        is_active=True,
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="STAFF_CREATED",
        entity_type="staff_users",
        entity_id=user.id,
        new_values={"name": user.name, "email": user.email, "role": user.role.value},
    )
    db.commit()
    db.refresh(user)
    return user
