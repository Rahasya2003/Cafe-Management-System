from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.core.permissions import CurrentStaff, require_manager_or_owner
from app.db.session import get_db
from app.modules.menu.service import (
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    MenuItemCreate,
    MenuItemOut,
    MenuItemUpdate,
    archive_category,
    archive_menu_item,
    create_category,
    create_menu_item,
    list_categories,
    list_menu_items,
    remove_item_image,
    replace_item_image,
    update_category,
    update_menu_item,
)

router = APIRouter(prefix="/menu-admin", tags=["menu-management"])


@router.get("/categories", response_model=list[CategoryOut])
def get_categories(
    include_archived: bool = False,
    _: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return list_categories(db, include_archived=include_archived)


@router.post("/categories", response_model=CategoryOut, status_code=201)
def post_category(
    payload: CategoryCreate,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return create_category(db, payload, actor_id=actor.id, actor_role=actor.role.value)


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def patch_category(
    category_id: str,
    payload: CategoryUpdate,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return update_category(
        db, category_id, payload, actor_id=actor.id, actor_role=actor.role.value
    )


@router.delete("/categories/{category_id}", response_model=CategoryOut)
def delete_category(
    category_id: str,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return archive_category(db, category_id, actor_id=actor.id, actor_role=actor.role.value)


@router.get("/items", response_model=list[MenuItemOut])
def get_items(
    category_id: str | None = None,
    include_archived: bool = False,
    _: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return list_menu_items(db, category_id=category_id, include_archived=include_archived)


@router.post("/items", response_model=MenuItemOut, status_code=201)
def post_item(
    payload: MenuItemCreate,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return create_menu_item(db, payload, actor_id=actor.id, actor_role=actor.role.value)


@router.patch("/items/{item_id}", response_model=MenuItemOut)
def patch_item(
    item_id: str,
    payload: MenuItemUpdate,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return update_menu_item(db, item_id, payload, actor_id=actor.id, actor_role=actor.role.value)


@router.delete("/items/{item_id}", response_model=MenuItemOut)
def delete_item(
    item_id: str,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return archive_menu_item(db, item_id, actor_id=actor.id, actor_role=actor.role.value)


@router.post("/items/{item_id}/image", response_model=MenuItemOut)
async def upload_item_image(
    item_id: str,
    file: UploadFile = File(...),
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    raw = await file.read()
    return replace_item_image(
        db,
        item_id,
        data=raw,
        content_type=file.content_type or "",
        actor_id=actor.id,
        actor_role=actor.role.value,
    )


@router.delete("/items/{item_id}/image", response_model=MenuItemOut)
def delete_item_image(
    item_id: str,
    actor: CurrentStaff = Depends(require_manager_or_owner),
    db: Session = Depends(get_db),
):
    return remove_item_image(db, item_id, actor_id=actor.id, actor_role=actor.role.value)
