from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.core.money import to_decimal
from app.core.storage import get_file_storage
from app.db.models import (
    FileMetadata,
    MenuCategory,
    MenuItem,
    MenuModifier,
    MenuModifierGroup,
    ModifierSelectionType,
)
from app.modules.audit.service import record_audit_log


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower().strip()).strip("-")
    return slug or "category"


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class ModifierOut(BaseModel):
    id: str
    name: str
    price_delta: Decimal
    is_available: bool
    sort_order: int


class ModifierGroupOut(BaseModel):
    id: str
    name: str
    selection_type: ModifierSelectionType
    is_required: bool
    min_select: int
    max_select: int
    sort_order: int
    modifiers: list[ModifierOut] = []


class MenuItemOut(BaseModel):
    id: str
    category_id: str
    category_name: str
    name: str
    description: str | None
    price: Decimal
    tax_rate_bps: int
    image_url: str | None
    prep_notes: str | None
    is_veg: bool
    is_available: bool
    is_hidden: bool
    archived_at: datetime | None
    sort_order: int
    modifier_groups: list[ModifierGroupOut] = []


class CategoryOut(BaseModel):
    id: str
    name: str
    slug: str
    description: str | None
    sort_order: int
    is_active: bool
    archived_at: datetime | None


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=300)
    sort_order: int = 0


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=300)
    sort_order: int | None = None
    is_active: bool | None = None


class ModifierInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    price_delta: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    is_available: bool = True
    sort_order: int = 0


class ModifierGroupInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    selection_type: ModifierSelectionType = ModifierSelectionType.MULTIPLE
    is_required: bool = False
    min_select: int = Field(default=0, ge=0, le=20)
    max_select: int = Field(default=5, ge=1, le=20)
    sort_order: int = 0
    modifiers: list[ModifierInput] = Field(default_factory=list, min_length=1)

    @model_validator(mode="after")
    def validate_bounds(self) -> "ModifierGroupInput":
        if self.min_select > self.max_select:
            raise ValueError("min_select cannot exceed max_select.")
        if self.is_required and self.min_select < 1:
            self.min_select = 1
        if self.selection_type == ModifierSelectionType.SINGLE and self.max_select != 1:
            self.max_select = 1
        return self


class MenuItemCreate(BaseModel):
    category_id: str
    name: str = Field(min_length=1, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    price: Decimal = Field(gt=Decimal("0.00"), le=Decimal("99999.99"))
    tax_rate_bps: int = Field(default=500, ge=0, le=2800)
    prep_notes: str | None = Field(default=None, max_length=300)
    is_veg: bool = True
    is_available: bool = True
    is_hidden: bool = False
    sort_order: int = 0
    modifier_groups: list[ModifierGroupInput] = Field(default_factory=list)


class MenuItemUpdate(BaseModel):
    category_id: str | None = None
    name: str | None = Field(default=None, min_length=1, max_length=140)
    description: str | None = Field(default=None, max_length=500)
    price: Decimal | None = Field(default=None, gt=Decimal("0.00"), le=Decimal("99999.99"))
    tax_rate_bps: int | None = Field(default=None, ge=0, le=2800)
    prep_notes: str | None = Field(default=None, max_length=300)
    is_veg: bool | None = None
    is_available: bool | None = None
    is_hidden: bool | None = None
    sort_order: int | None = None


class PublicCategoryOut(BaseModel):
    id: str
    name: str
    slug: str
    description: str | None
    items: list[MenuItemOut]


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------


def serialize_item(item: MenuItem) -> MenuItemOut:
    groups = sorted(item.modifier_groups, key=lambda g: (g.sort_order, g.name))
    return MenuItemOut(
        id=item.id,
        category_id=item.category_id,
        category_name=item.category.name if item.category else "",
        name=item.name,
        description=item.description,
        price=to_decimal(item.price),
        tax_rate_bps=item.tax_rate_bps,
        image_url=item.image_url,
        prep_notes=item.prep_notes,
        is_veg=item.is_veg,
        is_available=item.is_available,
        is_hidden=item.is_hidden,
        archived_at=item.archived_at,
        sort_order=item.sort_order,
        modifier_groups=[
            ModifierGroupOut(
                id=g.id,
                name=g.name,
                selection_type=g.selection_type,
                is_required=g.is_required,
                min_select=g.min_select,
                max_select=g.max_select,
                sort_order=g.sort_order,
                modifiers=[
                    ModifierOut(
                        id=m.id,
                        name=m.name,
                        price_delta=to_decimal(m.price_delta),
                        is_available=m.is_available,
                        sort_order=m.sort_order,
                    )
                    for m in sorted(g.modifiers, key=lambda x: (x.sort_order, x.name))
                ],
            )
            for g in groups
        ],
    )


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


def list_categories(db: Session, *, include_archived: bool = False) -> list[MenuCategory]:
    q = db.query(MenuCategory)
    if not include_archived:
        q = q.filter(MenuCategory.archived_at.is_(None))
    return q.order_by(MenuCategory.sort_order, MenuCategory.name).all()


def create_category(
    db: Session, data: CategoryCreate, *, actor_id: str, actor_role: str
) -> MenuCategory:
    slug = slugify(data.name)
    category = MenuCategory(
        name=data.name.strip(),
        slug=slug,
        description=data.description.strip() if data.description else None,
        sort_order=data.sort_order,
        is_active=True,
    )
    db.add(category)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, "CATEGORY_EXISTS", f"Category '{data.name}' already exists.") from exc

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_CATEGORY_CREATED",
        entity_type="menu_categories",
        entity_id=category.id,
        new_values={"name": category.name, "slug": category.slug},
    )
    db.commit()
    db.refresh(category)
    return category


def update_category(
    db: Session,
    category_id: str,
    data: CategoryUpdate,
    *,
    actor_id: str,
    actor_role: str,
) -> MenuCategory:
    category = db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
    if not category:
        raise AppError(404, "CATEGORY_NOT_FOUND", "Category not found.")

    patch = data.model_dump(exclude_unset=True)
    old_values = {k: getattr(category, k) for k in patch}
    for k, v in patch.items():
        setattr(category, k, v.strip() if isinstance(v, str) else v)

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_CATEGORY_UPDATED",
        entity_type="menu_categories",
        entity_id=category.id,
        old_values=old_values,
        new_values=patch,
    )
    db.commit()
    db.refresh(category)
    return category


def archive_category(
    db: Session, category_id: str, *, actor_id: str, actor_role: str
) -> MenuCategory:
    category = db.query(MenuCategory).filter(MenuCategory.id == category_id).first()
    if not category:
        raise AppError(404, "CATEGORY_NOT_FOUND", "Category not found.")
    category.is_active = False
    category.archived_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_CATEGORY_ARCHIVED",
        entity_type="menu_categories",
        entity_id=category.id,
    )
    db.commit()
    db.refresh(category)
    return category


# ---------------------------------------------------------------------------
# Items & Modifiers
# ---------------------------------------------------------------------------


def list_menu_items(
    db: Session,
    *,
    category_id: str | None = None,
    include_archived: bool = False,
) -> list[MenuItemOut]:
    q = db.query(MenuItem).options(
        selectinload(MenuItem.category),
        selectinload(MenuItem.modifier_groups).selectinload(MenuModifierGroup.modifiers),
    )
    if not include_archived:
        q = q.filter(MenuItem.archived_at.is_(None))
    if category_id:
        q = q.filter(MenuItem.category_id == category_id)
    items = q.order_by(MenuItem.sort_order, MenuItem.name).all()
    return [serialize_item(i) for i in items]


def get_menu_item(db: Session, item_id: str) -> MenuItem:
    item = (
        db.query(MenuItem)
        .options(
            selectinload(MenuItem.category),
            selectinload(MenuItem.modifier_groups).selectinload(MenuModifierGroup.modifiers),
        )
        .filter(MenuItem.id == item_id)
        .first()
    )
    if not item:
        raise AppError(404, "MENU_ITEM_NOT_FOUND", "Menu item not found.")
    return item


def create_menu_item(
    db: Session, data: MenuItemCreate, *, actor_id: str, actor_role: str
) -> MenuItemOut:
    cat = (
        db.query(MenuCategory)
        .filter(MenuCategory.id == data.category_id, MenuCategory.archived_at.is_(None))
        .first()
    )
    if not cat:
        raise AppError(404, "CATEGORY_NOT_FOUND", "Active category not found.")

    item = MenuItem(
        category_id=data.category_id,
        name=data.name.strip(),
        description=data.description.strip() if data.description else None,
        price=to_decimal(data.price),
        tax_rate_bps=data.tax_rate_bps,
        prep_notes=data.prep_notes.strip() if data.prep_notes else None,
        is_veg=data.is_veg,
        is_available=data.is_available,
        is_hidden=data.is_hidden,
        sort_order=data.sort_order,
    )
    db.add(item)
    db.flush()

    for grp in data.modifier_groups:
        group_row = MenuModifierGroup(
            menu_item_id=item.id,
            name=grp.name.strip(),
            selection_type=grp.selection_type,
            is_required=grp.is_required,
            min_select=grp.min_select,
            max_select=grp.max_select,
            sort_order=grp.sort_order,
        )
        db.add(group_row)
        db.flush()
        for mod in grp.modifiers:
            db.add(
                MenuModifier(
                    modifier_group_id=group_row.id,
                    name=mod.name.strip(),
                    price_delta=to_decimal(mod.price_delta),
                    is_available=mod.is_available,
                    sort_order=mod.sort_order,
                )
            )

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_ITEM_CREATED",
        entity_type="menu_items",
        entity_id=item.id,
        new_values={"name": item.name, "price": str(item.price), "category_id": item.category_id},
    )
    db.commit()
    return serialize_item(get_menu_item(db, item.id))


def update_menu_item(
    db: Session,
    item_id: str,
    data: MenuItemUpdate,
    *,
    actor_id: str,
    actor_role: str,
) -> MenuItemOut:
    item = get_menu_item(db, item_id)
    patch = data.model_dump(exclude_unset=True)
    if "category_id" in patch:
        cat = (
            db.query(MenuCategory)
            .filter(MenuCategory.id == patch["category_id"], MenuCategory.archived_at.is_(None))
            .first()
        )
        if not cat:
            raise AppError(404, "CATEGORY_NOT_FOUND", "Active category not found.")

    old_values = {k: str(getattr(item, k)) for k in patch}
    for k, v in patch.items():
        if k == "price" and v is not None:
            setattr(item, k, to_decimal(v))
        elif isinstance(v, str):
            setattr(item, k, v.strip())
        else:
            setattr(item, k, v)

    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_ITEM_UPDATED",
        entity_type="menu_items",
        entity_id=item.id,
        old_values=old_values,
        new_values={k: str(v) for k, v in patch.items()},
    )
    db.commit()
    return serialize_item(get_menu_item(db, item.id))


def archive_menu_item(
    db: Session, item_id: str, *, actor_id: str, actor_role: str
) -> MenuItemOut:
    """Soft-delete/archive preserves historical order item snapshots cleanly."""
    item = get_menu_item(db, item_id)
    item.archived_at = datetime.now(timezone.utc)
    item.is_available = False
    item.is_hidden = True
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_ITEM_ARCHIVED",
        entity_type="menu_items",
        entity_id=item.id,
    )
    db.commit()
    return serialize_item(get_menu_item(db, item.id))


def replace_item_image(
    db: Session,
    item_id: str,
    *,
    data: bytes,
    content_type: str,
    actor_id: str,
    actor_role: str,
) -> MenuItemOut:
    item = get_menu_item(db, item_id)
    storage = get_file_storage()
    stored = storage.save_image(data, content_type, folder="menu")

    old_file_id = item.image_file_id
    meta = FileMetadata(
        storage_key=stored.storage_key,
        url=stored.url,
        mime_type=stored.mime_type,
        size_bytes=stored.size_bytes,
        uploaded_by_id=actor_id,
    )
    db.add(meta)
    db.flush()

    item.image_file_id = meta.id
    item.image_url = stored.url
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_ITEM_IMAGE_UPDATED",
        entity_type="menu_items",
        entity_id=item.id,
        new_values={"storage_key": stored.storage_key, "size_bytes": stored.size_bytes},
    )
    db.commit()

    # Best-effort cleanup of replaced file after commit
    if old_file_id:
        old_meta = db.query(FileMetadata).filter(FileMetadata.id == old_file_id).first()
        if old_meta:
            try:
                storage.delete(old_meta.storage_key)
            except Exception:
                pass

    return serialize_item(get_menu_item(db, item.id))


def remove_item_image(
    db: Session, item_id: str, *, actor_id: str, actor_role: str
) -> MenuItemOut:
    item = get_menu_item(db, item_id)
    old_file_id = item.image_file_id
    item.image_file_id = None
    item.image_url = None
    record_audit_log(
        db,
        actor_id=actor_id,
        actor_role=actor_role,
        action="MENU_ITEM_IMAGE_REMOVED",
        entity_type="menu_items",
        entity_id=item.id,
    )
    db.commit()

    if old_file_id:
        old_meta = db.query(FileMetadata).filter(FileMetadata.id == old_file_id).first()
        if old_meta:
            try:
                get_file_storage().delete(old_meta.storage_key)
            except Exception:
                pass

    return serialize_item(get_menu_item(db, item.id))


def get_public_menu_categories(db: Session) -> list[PublicCategoryOut]:
    categories = (
        db.query(MenuCategory)
        .filter(MenuCategory.is_active.is_(True), MenuCategory.archived_at.is_(None))
        .order_by(MenuCategory.sort_order, MenuCategory.name)
        .all()
    )
    items = (
        db.query(MenuItem)
        .options(
            selectinload(MenuItem.category),
            selectinload(MenuItem.modifier_groups).selectinload(MenuModifierGroup.modifiers),
        )
        .filter(MenuItem.is_hidden.is_(False), MenuItem.archived_at.is_(None))
        .order_by(MenuItem.sort_order, MenuItem.name)
        .all()
    )
    by_cat: dict[str, list[MenuItemOut]] = {}
    for item in items:
        by_cat.setdefault(item.category_id, []).append(serialize_item(item))

    result: list[PublicCategoryOut] = []
    for cat in categories:
        cat_items = by_cat.get(cat.id, [])
        if cat_items:
            result.append(
                PublicCategoryOut(
                    id=cat.id,
                    name=cat.name,
                    slug=cat.slug,
                    description=cat.description,
                    items=cat_items,
                )
            )
    return result
