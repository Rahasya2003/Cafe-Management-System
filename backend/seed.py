"""Development-only seed script. Refuses to run in production."""
from __future__ import annotations

import os
from decimal import Decimal

from app.core.config import get_settings
from app.core.security import encrypt_qr_token, generate_qr_token, hash_secret, sha256_hex
from app.db.models import (
    CafeTable,
    MenuCategory,
    MenuItem,
    MenuModifier,
    MenuModifierGroup,
    ModifierSelectionType,
    StaffRole,
    StaffUser,
)
from app.db.session import SessionLocal
from app.modules.settings.service import get_or_create_settings


def main() -> None:
    settings = get_settings()
    if settings.environment == "production":
        raise RuntimeError("REFUSED: seed.py must never run when ENVIRONMENT=production.")

    db = SessionLocal()
    try:
        get_or_create_settings(db)

        owner_email = os.getenv("SEED_OWNER_EMAIL", "owner@cafe.local").lower()
        owner_pw = os.getenv("SEED_OWNER_PASSWORD", "Owner@12345")
        manager_email = os.getenv("SEED_MANAGER_EMAIL", "manager@cafe.local").lower()
        manager_pw = os.getenv("SEED_MANAGER_PASSWORD", "Manager@12345")
        kitchen_email = os.getenv("SEED_KITCHEN_EMAIL", "kitchen@cafe.local").lower()
        kitchen_pw = os.getenv("SEED_KITCHEN_PASSWORD", "Kitchen@12345")
        kitchen_pin = os.getenv("SEED_KITCHEN_PIN", "2468")

        for email, name, role, pw, pin in [
            (owner_email, "Cafe Owner", StaffRole.OWNER, owner_pw, None),
            (manager_email, "Floor Manager", StaffRole.MANAGER, manager_pw, None),
            (kitchen_email, "Head Chef", StaffRole.KITCHEN, kitchen_pw, kitchen_pin),
        ]:
            if not db.query(StaffUser).filter(StaffUser.email == email).first():
                db.add(
                    StaffUser(
                        name=name,
                        email=email,
                        role=role,
                        password_hash=hash_secret(pw),
                        pin_hash=hash_secret(pin) if pin else None,
                        is_active=True,
                    )
                )

        # 10 Tables (T-01 through T-10) with unique permanent QR tokens
        qr_urls: list[str] = []
        base = settings.frontend_base_url.rstrip("/")
        for idx in range(1, 11):
            code = f"T-{idx:02d}"
            existing = db.query(CafeTable).filter(CafeTable.code == code).first()
            if existing:
                continue
            raw_token = generate_qr_token()
            area = "Window" if idx <= 3 else ("Main Floor" if idx <= 7 else "Patio")
            capacity = 2 if idx <= 3 else (4 if idx <= 8 else 6)
            db.add(
                CafeTable(
                    code=code,
                    label=f"Table {idx:02d}",
                    area=area,
                    capacity=capacity,
                    sort_order=idx,
                    qr_token_hash=sha256_hex(raw_token),
                    qr_token_encrypted=encrypt_qr_token(raw_token),
                    qr_token_prefix=raw_token[:6],
                    qr_version=1,
                    is_active=True,
                )
            )
            qr_urls.append(f"  {code}: {base}/menu/{raw_token}")

        # Sample Menu Categories & Items (tax-inclusive prices)
        if db.query(MenuCategory).count() == 0:
            coffee = MenuCategory(name="Hot Coffee", slug="hot-coffee", sort_order=1)
            cold = MenuCategory(name="Cold Beverages", slug="cold-beverages", sort_order=2)
            bites = MenuCategory(name="Bites & Sandwiches", slug="bites-sandwiches", sort_order=3)
            bakery = MenuCategory(name="Bakery & Desserts", slug="bakery-desserts", sort_order=4)
            db.add_all([coffee, cold, bites, bakery])
            db.flush()

            cappuccino = MenuItem(
                category_id=coffee.id,
                name="Cappuccino",
                description="Double espresso with silky microfoam (tax-inclusive).",
                price=Decimal("180.00"),
                is_veg=True,
                sort_order=1,
            )
            db.add(cappuccino)
            db.flush()
            size_group = MenuModifierGroup(
                menu_item_id=cappuccino.id,
                name="Cup Size",
                selection_type=ModifierSelectionType.SINGLE,
                is_required=True,
                min_select=1,
                max_select=1,
                sort_order=1,
            )
            db.add(size_group)
            db.flush()
            db.add_all(
                [
                    MenuModifier(modifier_group_id=size_group.id, name="Regular", price_delta=Decimal("0.00"), sort_order=1),
                    MenuModifier(modifier_group_id=size_group.id, name="Large", price_delta=Decimal("50.00"), sort_order=2),
                ]
            )

            db.add_all(
                [
                    MenuItem(category_id=coffee.id, name="Filter Coffee", description="Classic South Indian decoction with frothy milk.", price=Decimal("120.00"), sort_order=2),
                    MenuItem(category_id=cold.id, name="Classic Cold Brew", description="18-hour slow-steeped Chikmagalur Arabica.", price=Decimal("210.00"), sort_order=1),
                    MenuItem(category_id=cold.id, name="Iced Mocha", description="Dark chocolate, espresso & chilled milk.", price=Decimal("230.00"), sort_order=2),
                    MenuItem(category_id=bites.id, name="Paneer Tikka Sourdough", description="Smoky paneer tikka & mint chutney.", price=Decimal("290.00"), sort_order=1),
                    MenuItem(category_id=bites.id, name="Smoked Chicken Club", description="Herb-roasted chicken & fries.", price=Decimal("340.00"), is_veg=False, sort_order=2),
                    MenuItem(category_id=bakery.id, name="Butter Croissant", description="Flaky French-butter pastry.", price=Decimal("160.00"), sort_order=1),
                    MenuItem(category_id=bakery.id, name="Walnut Brownie", description="Warm dark chocolate brownie.", price=Decimal("190.00"), sort_order=2),
                ]
            )

        db.commit()
        print("Seed complete (development only).")
        print(f"  Owner:   {owner_email} / {owner_pw}")
        print(f"  Manager: {manager_email} / {manager_pw}")
        print(f"  Kitchen: {kitchen_email} / {kitchen_pw} (PIN: {kitchen_pin})")
        if qr_urls:
            print("Generated 10 table QR URLs:")
            for u in qr_urls:
                print(u)
    finally:
        db.close()


if __name__ == "__main__":
    main()
