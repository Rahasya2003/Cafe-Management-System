from datetime import date, datetime, timezone

from app.db.models import OrderNumberResetPolicy
from app.modules.orders.service import compute_business_date, format_order_number


def test_business_date_ist_midnight_cutoff():
    # 2026-12-27 01:30 IST == 2026-12-26 20:00 UTC
    dt_utc = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)
    # With 0 cutoff -> Dec 27
    assert compute_business_date(dt_utc, "Asia/Kolkata", cutoff_hour=0) == date(2026, 12, 27)
    # With 4 AM cutoff -> still Dec 26 service day!
    assert compute_business_date(dt_utc, "Asia/Kolkata", cutoff_hour=4) == date(2026, 12, 26)


def test_business_date_never_reset():
    dt_utc = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    assert (
        compute_business_date(dt_utc, "Asia/Kolkata", reset_policy=OrderNumberResetPolicy.NEVER)
        == date(2000, 1, 1)
    )


def test_format_order_number():
    assert format_order_number(1) == "#001"
    assert format_order_number(42) == "#042"
    assert format_order_number(1005) == "#1005"
