from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

TWO_DP = Decimal("0.01")
ZERO = Decimal("0.00")
BPS_DIVISOR = Decimal("10000")


def to_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, Decimal):
        return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def split_gst(tax_amount: Decimal) -> tuple[Decimal, Decimal]:
    """Split GST into CGST and SGST guaranteeing cgst + sgst == tax_amount."""
    tax = to_decimal(tax_amount)
    cgst = (tax / Decimal("2")).quantize(TWO_DP, rounding=ROUND_DOWN)
    sgst = (tax - cgst).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return cgst, sgst


@dataclass(frozen=True)
class TaxBreakdown:
    gross_amount: Decimal
    taxable_amount: Decimal
    tax_amount: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    net_payable: Decimal


def compute_tax_inclusive(gross_amount: Decimal, tax_rate_bps: int) -> TaxBreakdown:
    """
    Tax-inclusive pricing (locked decision A6):
    menu price already includes GST.
    """
    gross = to_decimal(gross_amount)
    if tax_rate_bps <= 0 or gross <= ZERO:
        return TaxBreakdown(
            gross_amount=gross,
            taxable_amount=gross,
            tax_amount=ZERO,
            cgst_amount=ZERO,
            sgst_amount=ZERO,
            net_payable=gross,
        )

    rate = Decimal(tax_rate_bps)
    taxable = (gross * BPS_DIVISOR / (BPS_DIVISOR + rate)).quantize(
        TWO_DP, rounding=ROUND_HALF_UP
    )
    tax = (gross - taxable).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    cgst, sgst = split_gst(tax)
    return TaxBreakdown(
        gross_amount=gross,
        taxable_amount=taxable,
        tax_amount=tax,
        cgst_amount=cgst,
        sgst_amount=sgst,
        net_payable=gross,
    )


def compute_service_charge(base_amount: Decimal, service_charge_bps: int) -> Decimal:
    if service_charge_bps <= 0 or base_amount <= ZERO:
        return ZERO
    return (
        to_decimal(base_amount) * Decimal(service_charge_bps) / BPS_DIVISOR
    ).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def compute_bill_totals(
    line_gross_total: Decimal,
    tax_rate_bps: int,
    discount_amount: Decimal = ZERO,
    service_charge_bps: int = 0,
    tax_mode: str = "INCLUSIVE",
) -> dict[str, Decimal]:
    """
    Compute exact bill totals using DECIMAL arithmetic.
    Default mode is INCLUSIVE per locked decision A6.
    """
    subtotal = to_decimal(line_gross_total)
    discount = min(subtotal, max(ZERO, to_decimal(discount_amount)))
    after_discount = max(ZERO, subtotal - discount)

    if tax_mode == "EXCLUSIVE":
        taxable = after_discount
        tax = (taxable * Decimal(tax_rate_bps) / BPS_DIVISOR).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        cgst, sgst = split_gst(tax)
        service_charge = compute_service_charge(taxable, service_charge_bps)
        total = (taxable + tax + service_charge).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    else:
        breakdown = compute_tax_inclusive(after_discount, tax_rate_bps)
        taxable = breakdown.taxable_amount
        tax = breakdown.tax_amount
        cgst = breakdown.cgst_amount
        sgst = breakdown.sgst_amount
        service_charge = compute_service_charge(after_discount, service_charge_bps)
        total = (after_discount + service_charge).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    return {
        "subtotal": subtotal,
        "discount_amount": discount,
        "taxable_amount": taxable,
        "tax_amount": tax,
        "cgst_amount": cgst,
        "sgst_amount": sgst,
        "service_charge": service_charge,
        "total_amount": total,
    }
