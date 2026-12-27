import pytest

from app.core.errors import AppError
from app.core.storage import validate_image
from app.modules.menu.service import ModifierGroupInput, ModifierInput, slugify


def test_slugify_normalizes_category_names():
    assert slugify("Hot Coffee & Tea!") == "hot-coffee-tea"
    assert slugify("  Bites / Sandwiches  ") == "bites-sandwiches"


def test_validate_image_rejects_bad_mime_and_empty_file():
    with pytest.raises(AppError, match="JPEG, PNG, and WebP"):
        validate_image(b"abc", "image/svg+xml")

    with pytest.raises(AppError, match="empty"):
        validate_image(b"", "image/png")

    assert validate_image(b"valid-bytes", "image/webp") == ".webp"


def test_modifier_group_enforces_required_and_single_bounds():
    grp = ModifierGroupInput(
        name="Cup Size",
        selection_type="SINGLE",
        is_required=True,
        min_select=0,
        max_select=3,
        modifiers=[ModifierInput(name="Regular")],
    )
    assert grp.min_select == 1
    assert grp.max_select == 1
