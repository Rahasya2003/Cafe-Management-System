from app.db.models import DerivedOrderStatus, OrderItemStatus
from app.modules.kitchen.service import derive_order_status


def test_derive_order_status_partial_delivery():
    assert (
        derive_order_status([OrderItemStatus.DELIVERED, OrderItemStatus.IN_PROGRESS])
        == DerivedOrderStatus.PARTIALLY_DELIVERED
    )
    assert (
        derive_order_status([OrderItemStatus.DELIVERED, OrderItemStatus.NEW, OrderItemStatus.CANCELLED])
        == DerivedOrderStatus.PARTIALLY_DELIVERED
    )


def test_derive_order_status_terminal_and_new():
    assert derive_order_status([OrderItemStatus.NEW, OrderItemStatus.NEW]) == DerivedOrderStatus.NEW
    assert (
        derive_order_status([OrderItemStatus.DELIVERED, OrderItemStatus.CANCELLED])
        == DerivedOrderStatus.DELIVERED
    )
    assert derive_order_status([OrderItemStatus.CANCELLED]) == DerivedOrderStatus.CANCELLED
    assert (
        derive_order_status([OrderItemStatus.READY, OrderItemStatus.NEW])
        == DerivedOrderStatus.IN_PROGRESS
    )
