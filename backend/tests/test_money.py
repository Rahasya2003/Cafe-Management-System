from decimal import Decimal

from app.core.money import compute_bill_totals, compute_tax_inclusive, split_gst


def test_split_gst_always_sums_to_tax():
    for tax in ["0.01", "5.00", "9.05", "11.11", "99.99"]:
        amount = Decimal(tax)
        cgst, sgst = split_gst(amount)
        assert cgst + sgst == amount


def test_tax_inclusive_5_percent_gst():
    breakdown = compute_tax_inclusive(Decimal("210.00"), 500)
    assert breakdown.taxable_amount == Decimal("200.00")
    assert breakdown.tax_amount == Decimal("10.00")
    assert breakdown.cgst_amount == Decimal("5.00")
    assert breakdown.sgst_amount == Decimal("5.00")
    assert breakdown.net_payable == Decimal("210.00")


def test_tax_inclusive_with_optional_service_charge():
    totals = compute_bill_totals(
        line_gross_total=Decimal("210.00"),
        tax_rate_bps=500,
        discount_amount=Decimal("0.00"),
        service_charge_bps=500,
        tax_mode="INCLUSIVE",
    )
    assert totals["tax_amount"] == Decimal("10.00")
    assert totals["service_charge"] == Decimal("10.50")
    assert totals["total_amount"] == Decimal("220.50")


def test_default_service_charge_is_zero():
    totals = compute_bill_totals(Decimal("180.00"), 500)
    assert totals["service_charge"] == Decimal("0.00")
    assert totals["total_amount"] == Decimal("180.00")
