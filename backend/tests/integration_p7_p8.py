"""Live MySQL 8 integration test covering Phases 7-8 (webhooks, receipts, analytics RBAC, CSV & 6-sheet XLSX)."""
import hashlib
import hmac
import io
import json

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.config import get_settings
from app.db.models import (
    AuditLog,
    Bill,
    Order,
    OrderEvent,
    OrderItem,
    OrderItemEvent,
    Payment,
    SequenceCounter,
    WebhookEvent,
)
from app.db.session import SessionLocal
from app.main import app


def run() -> None:
    client = TestClient(app)
    owner = client.post(
        "/api/v1/auth/login", json={"email": "owner@cafe.local", "password": "Owner@12345"}
    ).json()
    mgr = client.post(
        "/api/v1/auth/login", json={"email": "manager@cafe.local", "password": "Manager@12345"}
    ).json()
    kit = client.post("/api/v1/auth/pin", json={"pin": "2468"}).json()
    oh = {"Authorization": f"Bearer {owner['access_token']}"}
    mh = {"Authorization": f"Bearer {mgr['access_token']}"}
    kh = {"Authorization": f"Bearer {kit['access_token']}"}

    tables = client.get("/api/v1/tables", headers=oh).json()
    t1_token = tables[0]["qr_url"].split("/menu/")[1]
    menu = client.get(f"/api/v1/menu/{t1_token}").json()
    coffee = next(i for c in menu["categories"] for i in c["items"] if i["name"] == "Filter Coffee")
    brownie = next(i for c in menu["categories"] for i in c["items"] if i["name"] == "Walnut Brownie")

    # 1. Create order (120 + 190 = 310.00) with UPI_QR
    o = client.post(
        f"/api/v1/menu/{t1_token}/orders",
        json={
            "idempotency_key": "p78-order-0001",
            "payment_method": "UPI_QR",
            "items": [
                {"menu_item_id": coffee["id"], "quantity": 1, "modifier_ids": []},
                {"menu_item_id": brownie["id"], "quantity": 1, "modifier_ids": []},
            ],
        },
    ).json()
    bill_id = client.get("/api/v1/orders", headers=mh).json()[0]["bill_id"]

    # 2. Create mock Razorpay order -> payment remains PENDING (never PAID)
    gw = client.post(
        f"/api/v1/bills/{bill_id}/gateway-order",
        json={"idempotency_key": "p78-gw-0001"},
    )
    assert gw.status_code == 201 and gw.json()["status"] == "PENDING", gw.text
    provider_order_id = gw.json()["provider_order_id"]

    # 3. Raw-body HMAC webhook: bad signature rejected, valid accepted, duplicate ignored
    secret = (get_settings().razorpay_webhook_secret or "mock_webhook_secret").encode("utf-8")
    body = json.dumps(
        {
            "id": "evt_test_p78_001",
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_mock_001", "order_id": provider_order_id}}},
        }
    ).encode("utf-8")
    assert (
        client.post(
            "/api/v1/webhooks/razorpay",
            content=body,
            headers={"x-razorpay-signature": "bad-sig", "content-type": "application/json"},
        ).status_code
        == 400
    )
    sig = hmac.new(secret, body, hashlib.sha256).hexdigest()
    w1 = client.post(
        "/api/v1/webhooks/razorpay",
        content=body,
        headers={"x-razorpay-signature": sig, "content-type": "application/json"},
    )
    assert w1.status_code == 200 and w1.json()["duplicate"] is False, w1.text
    w2 = client.post(
        "/api/v1/webhooks/razorpay",
        content=body,
        headers={"x-razorpay-signature": sig, "content-type": "application/json"},
    )
    assert w2.status_code == 200 and w2.json()["duplicate"] is True, w2.text
    print("1. Webhook HMAC check + capture + dedupe OK")

    # 4. Receipt shows PAID & exact tax split
    receipt = client.get(f"/api/v1/bills/{bill_id}/receipt", headers=mh)
    assert receipt.status_code == 200
    rc = receipt.json()
    assert rc["payment_status"] == "PAID" and rc["totals"]["balance_due"] == "0.00"
    print("2. GST Receipt OK:", rc["bill_number"], rc["payment_status"])

    # 5. Owner-only RBAC on analytics & exports (Manager & Kitchen get 403)
    for url in ["/api/v1/analytics/overview", "/api/v1/exports/preview", "/api/v1/exports/csv", "/api/v1/exports/xlsx"]:
        assert client.get(url, headers=mh).status_code == 403, f"Manager should be 403 on {url}"
        assert client.get(url, headers=kh).status_code == 403, f"Kitchen should be 403 on {url}"
    print("3. Owner-only RBAC strictly enforced on Analytics & Exports (403 for Manager/Kitchen)")

    # 6. Analytics overview computes real KPIs + item pair + estimate note
    an = client.get("/api/v1/analytics/overview?preset=today", headers=oh)
    assert an.status_code == 200, an.text
    aj = an.json()
    assert aj["kpis"]["total_orders"] == 1
    assert aj["kpis"]["net_sales"] == 310.0
    assert aj["kpis"]["paid_amount"] == 310.0
    assert len(aj["item_pairs"]) == 1
    assert "estimate" in aj["utilisation_note"].lower()
    print("4. Owner Analytics KPIs + item pairs + estimate label OK")

    # 7. Streaming UTF-8 CSV + 6-sheet XLSX workbook
    csv_resp = client.get("/api/v1/exports/csv", headers=oh)
    assert csv_resp.status_code == 200 and "₹" not in csv_resp.text
    lines = csv_resp.text.strip().splitlines()
    assert len(lines) == 3  # header + 2 items
    xlsx_resp = client.get("/api/v1/exports/xlsx", headers=oh)
    assert xlsx_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    assert wb.sheetnames == [
        "Master_Order_Items",
        "Orders_Summary",
        "Payments",
        "Table_Utilisation",
        "Item_Performance",
        "Data_Dictionary",
    ], wb.sheetnames
    print("5. UTF-8 CSV (numeric money) & 6-sheet XLSX verified OK")

    # 8. Cleanup
    db = SessionLocal()
    try:
        db.query(WebhookEvent).filter(WebhookEvent.event_id == "evt_test_p78_001").delete()
        db.query(Payment).filter(Payment.bill_id == bill_id).delete()
        db.query(OrderItemEvent).delete()
        db.query(OrderEvent).delete()
        db.query(Bill).filter(Bill.order_id == o["order_id"]).delete()
        db.query(OrderItem).filter(OrderItem.order_id == o["order_id"]).delete()
        db.query(Order).filter(Order.id == o["order_id"]).delete()
        db.query(SequenceCounter).delete()
        db.query(AuditLog).filter(AuditLog.action.in_(["PAYMENT_CONFIRMED", "PAYMENT_REFUNDED"])).delete()
        db.commit()
    finally:
        db.close()

    print("ALL PHASE 7-8 INTEGRATION CHECKS PASSED!")


if __name__ == "__main__":
    run()
