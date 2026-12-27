from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.permissions import CurrentStaff, require_owner
from app.db.session import get_db
from app.modules.analytics.service import get_owner_analytics

router = APIRouter(prefix="/analytics", tags=["owner-analytics"])


@router.get("/overview")
def analytics_overview(
    preset: str = "7d",
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
    category: str | None = None,
    payment_method: str | None = None,
    payment_status: str | None = None,
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return get_owner_analytics(
        db,
        preset=preset,
        start_date=start_date,
        end_date=end_date,
        table_code=table_code,
        category=category,
        payment_method=payment_method,
        payment_status=payment_status,
    )
