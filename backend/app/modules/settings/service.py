from __future__ import annotations

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.models import CafeSettings, OrderNumberResetPolicy, TaxMode, UpiMode
from app.modules.audit.service import record_audit_log


DEFAULT_OPENING_HOURS = {
    "mon": {"open": "08:00", "close": "23:00"},
    "tue": {"open": "08:00", "close": "23:00"},
    "wed": {"open": "08:00", "close": "23:00"},
    "thu": {"open": "08:00", "close": "23:00"},
    "fri": {"open": "08:00", "close": "23:00"},
    "sat": {"open": "08:00", "close": "23:00"},
    "sun": {"open": "08:00", "close": "23:00"},
}


class CafeSettingsOut(BaseModel):
    cafe_name: str
    address: str
    phone: str
    gstin: str | None
    timezone: str
    currency: str
    opening_hours_json: dict
    business_day_cutoff_hour: int
    order_number_reset_policy: OrderNumberResetPolicy
    tax_mode: TaxMode
    default_tax_rate_bps: int
    service_charge_bps: int
    upi_mode: UpiMode
    upi_vpa: str | None
    upi_payee_name: str | None
    receipt_footer: str
    feature_flags_json: dict


class CafeSettingsUpdate(BaseModel):
    cafe_name: str | None = Field(default=None, min_length=1, max_length=160)
    address: str | None = Field(default=None, min_length=1, max_length=300)
    phone: str | None = Field(default=None, min_length=5, max_length=32)
    gstin: str | None = Field(default=None, max_length=32)
    timezone: str | None = None
    opening_hours_json: dict | None = None
    business_day_cutoff_hour: int | None = Field(default=None, ge=0, le=12)
    order_number_reset_policy: OrderNumberResetPolicy | None = None
    tax_mode: TaxMode | None = None
    default_tax_rate_bps: int | None = Field(default=None, ge=0, le=2800)
    service_charge_bps: int | None = Field(default=None, ge=0, le=2500)
    upi_mode: UpiMode | None = None
    upi_vpa: str | None = None
    upi_payee_name: str | None = None
    receipt_footer: str | None = Field(default=None, max_length=300)
    feature_flags_json: dict | None = None


def get_or_create_settings(db: Session) -> CafeSettings:
    row = db.query(CafeSettings).filter(CafeSettings.id == "default").first()
    if not row:
        row = CafeSettings(
            id="default",
            opening_hours_json=DEFAULT_OPENING_HOURS,
            tax_mode=TaxMode.INCLUSIVE,
            default_tax_rate_bps=500,
            service_charge_bps=0,
            order_number_reset_policy=OrderNumberResetPolicy.DAILY,
            business_day_cutoff_hour=0,
            upi_mode=UpiMode.DISABLED,
            feature_flags_json={"owner_analytics": True, "data_exports": True},
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def update_settings(
    db: Session,
    patch: CafeSettingsUpdate,
    *,
    actor_id: str,
    actor_role: str,
) -> CafeSettings:
    row = get_or_create_settings(db)
    updates = patch.model_dump(exclude_unset=True)
    old_values = {k: str(getattr(row, k)) for k in updates}
    for key, value in updates.items():
        setattr(row, key, value)
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="SETTINGS_UPDATED",
        entity_type="cafe_settings",
        entity_id="default",
        old_values=old_values,
        new_values={k: str(v) for k, v in updates.items()},
    )
    db.commit()
    db.refresh(row)
    return row
