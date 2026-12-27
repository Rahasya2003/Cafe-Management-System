"""Live MySQL 8 integration test covering Phases 1-6 (orders, KDS partial delivery, amendments)."""
from fastapi.testclient import TestClient

from app.db.models import (
    AuditLog,
    Bill,
    Order,
    OrderAmendment,
    OrderEvent,
    OrderItem,
    OrderItemEvent,
    SequenceCounter,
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

    # 1. Place customer order #001 with 2 items (120 + 190 = 310.00)
    r = client.post(
        f"/api/v1/menu/{t1_token}/orders",
        json={
            "idempotency_key": "p56-idem-0001",
            "payment_method": "CASH",
            "items": [
                {"menu_item_id": coffee["id"], "quantity": 1, "modifier_ids": []},
                {"menu_item_id": brownie["id"], "quantity": 1, "modifier_ids": []},
            ],
        },
    )
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["order_label"] == "#001"
    assert order["total_amount"] == "310.00"
    assert order["payment_status"] == "UNPAID"
    item1_id = order["items"][0]["id"]

    # 2. Kitchen progresses item 1 -> IN_PROGRESS -> READY -> DELIVERED => PARTIALLY_DELIVERED
    assert (
        client.patch(
            f"/api/v1/kitchen/items/{item1_id}/status",
            headers=kh,
            json={"status": "IN_PROGRESS"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/kitchen/items/{item1_id}/status",
            headers=kh,
            json={"status": "READY"},
        ).status_code
        == 200
    )
    done = client.patch(
        f"/api/v1/kitchen/items/{item1_id}/status",
        headers=kh,
        json={"status": "DELIVERED"},
    )
    assert done.status_code == 200 and done.json()["derived_status"] == "PARTIALLY_DELIVERED"

    # 3. Invalid reverse transition blocked
    bad = client.patch(
        f"/api/v1/kitchen/items/{item1_id}/status",
        headers=kh,
        json={"status": "NEW"},
    )
    assert bad.status_code == 409

    # 4. Manager adds extra Filter Coffee (120.00) -> linked amendment #001 · Add-on #1, new total 430.00
    amend = client.post(
        f"/api/v1/orders/{order['order_id']}/amendments",
        headers=mh,
        json={
            "reason": "Customer asked for one more coffee",
            "items": [{"menu_item_id": coffee["id"], "quantity": 1, "modifier_ids": []}],
        },
    )
    assert amend.status_code == 201, amend.text
    am = amend.json()
    assert am["ticket_label"] == "#001 · Add-on #1"
    assert am["new_order_total"] == "430.00"

    # 5. Kitchen queue shows both base ticket (with separated delivered/pending) & amendment ticket oldest-first
    queue = client.get("/api/v1/kitchen/queue", headers=kh).json()
    assert len(queue) == 2
    assert queue[0]["ticket_type"] == "ORDER" and queue[0]["order_label"] == "#001"
    assert len(queue[0]["delivered_items"]) == 1 and len(queue[0]["pending_items"]) == 1
    assert queue[1]["ticket_type"] == "AMENDMENT" and queue[1]["order_label"] == "#001 · Add-on #1"

    # 6. Clean up
    db = SessionLocal()
    try:
        db.query(OrderItemEvent).delete()
        db.query(OrderEvent).delete()
        db.query(Bill).filter(Bill.order_id == order["order_id"]).delete()
        db.query(OrderItem).filter(OrderItem.order_id == order["order_id"]).delete()
        db.query(OrderAmendment).filter(OrderAmendment.order_id == order["order_id"]).delete()
        db.query(Order).filter(Order.id == order["order_id"]).delete()
        db.query(SequenceCounter).delete()
        db.query(AuditLog).filter(AuditLog.action.in_(["ORDER_ITEM_STATUS_CHANGED", "ORDER_AMENDED"])).delete()
        db.commit()
    finally:
        db.close()

    print("ALL PHASE 5-6 INTEGRATION CHECKS PASSED!")


if __name__ == "__main__":
    run()
