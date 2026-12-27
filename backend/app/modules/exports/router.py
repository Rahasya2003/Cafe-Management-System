from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.core.permissions import CurrentStaff, require_owner
from app.db.session import get_db
from app.modules.exports.service import (
    build_master_xlsx_bytes,
    preview_export_counts,
    stream_master_csv,
)

router = APIRouter(prefix="/exports", tags=["data-exports"])


@router.get("/preview")
def export_preview(
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return preview_export_counts(db, start_date=start_date, end_date=end_date, table_code=table_code)


@router.get("/csv")
def export_csv(
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    gen = stream_master_csv(db, start_date=start_date, end_date=end_date, table_code=table_code)
    return StreamingResponse(
        gen,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cafe_master_data.csv"'},
    )


@router.get("/xlsx")
def export_xlsx(
    start_date: date | None = None,
    end_date: date | None = None,
    table_code: str | None = None,
    _: CurrentStaff = Depends(require_owner),
    db: Session = Depends(get_db),
):
    data = build_master_xlsx_bytes(db, start_date=start_date, end_date=end_date, table_code=table_code)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="cafe_master_data.xlsx"'},
    )
