"""Live MySQL 8 integration smoke tests for Phases 1-4."""
from fastapi.testclient import TestClient

from app.db.models import Bill, Order, OrderEvent, OrderItem, OrderItemEvent, SequenceCounter
from app.db.session import SessionLocal
from app.main import app


def run() -> None:
    client = TestClient(app)

    h = client.get("/api/v1/health")
    assert h.status_code == 200 and h.json()["database"] == "connected", h.text
    print("1. Health OK:", h.json()["database"])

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
    print("2. Logins OK:", owner["user"]["role"], mgr["user"]["role"], kit["user"]["role"])

    assert client.get("/api/v1/settings", headers=oh).status_code == 200
    assert client.get("/api/v1/settings", headers=mh).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=mh).status_code == 403
    assert client.get("/api/v1/tables", headers=kh).status_code == 403
    assert client.get("/api/v1/menu-admin/items", headers=kh).status_code == 403
    print("3. RBAC isolation OK (Owner 200, Manager 403 owner routes, Kitchen 403 ops routes)")

    tables = client.get("/api/v1/tables", headers=oh).json()
    assert len(tables) == 10
    t1_token = tables[0]["qr_url"].split("/menu/")[1]
    t2_token = tables[1]["qr_url"].split("/menu/")[1]
    assert client.get("/api/v1/menu/invalid-token-12345678").status_code == 404
    menu = client.get(f"/api/v1/menu/{t1_token}").json()
    assert menu["table"]["code"] == "T-01" and len(menu["categories"]) >= 4
    print("4. 10 Tables & QR resolution OK:", menu["table"]["code"], len(menu["categories"]), "categories")

    capp = next(i for c in menu["categories"] for i in c["items"] if i["name"] == "Cappuccino")
    size_mod = capp["modifier_groups"][0]["modifiers"][1]["id"]  # Large (+50)
    # UPI/QR must be rejected now (Cash only)
    upi_reject = client.post(
        f"/api/v1/menu/{t1_token}/orders",
        json={
            "idempotency_key": "smoke-test-upi-reject",
            "payment_method": "UPI_QR",
            "items": [{"menu_item_id": capp["id"], "quantity": 1, "modifier_ids": [size_mod]}],
        },
    )
    assert upi_reject.status_code == 400, upi_reject.text
    print("4b. UPI/QR rejected cleanly (Cash only enforced)")

    # Printable QR sheet returns 10 PNG data URLs
    qr_sheet = client.get("/api/v1/tables/qr-sheet", headers=oh)
    assert qr_sheet.status_code == 200 and len(qr_sheet.json()) == 10
    assert qr_sheet.json()[0]["qr_data_url"].startswith("data:image/png;base64,")
    assert client.get("/api/v1/tables/qr-sheet", headers=mh).status_code == 403
    print("4c. Printable 10-table QR sheet OK (Owner only)")

    payload = {
        "idempotency_key": "smoke-test-idem-0001",
        "payment_method": "CASH",
        "items": [{"menu_item_id": capp["id"], "quantity": 2, "modifier_ids": [size_mod], "notes": "Hot"}],
    }
    r1 = client.post(f"/api/v1/menu/{t1_token}/orders", json=payload)
    assert r1.status_code == 201, r1.text
    o1 = r1.json()
    assert o1["order_label"].startswith("#"), o1
    assert o1["total_amount"] == "460.00", o1
    assert o1["payment_status"] == "UNPAID", o1  # UPI NEVER auto-marked Paid
    r2 = client.post(f"/api/v1/menu/{t1_token}/orders", json=payload)
    assert r2.status_code == 201 and r2.json()["order_id"] == o1["order_id"]
    print("5. Atomic order #001 + tax-inclusive Decimal (460.00) + UNPAID + idempotency OK")

    assert (
        client.get(
            f"/api/v1/menu/{t2_token}/orders/{o1['order_id']}",
            params={"view_token": o1["guest_view_token"]},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/menu/{t1_token}/orders/{o1['order_id']}",
            params={"view_token": o1["guest_view_token"]},
        ).status_code
        == 200
    )
    print("6. Cross-table order isolation OK")

    # Clean up smoke test rows
    db = SessionLocal()
    try:
        db.query(OrderItemEvent).filter(
            OrderItemEvent.order_item_id.in_([i["id"] for i in o1["items"]])
        ).delete(synchronize_session=False)
        db.query(OrderEvent).filter(OrderEvent.order_id == o1["order_id"]).delete()
        db.query(Bill).filter(Bill.order_id == o1["order_id"]).delete()
        db.query(OrderItem).filter(OrderItem.order_id == o1["order_id"]).delete()
        db.query(Order).filter(Order.id == o1["order_id"]).delete()
        db.commit()
    finally:
        db.close()
    print("7. Cleanup OK — database ready!")


if __name__ == "__main__":
    run()
