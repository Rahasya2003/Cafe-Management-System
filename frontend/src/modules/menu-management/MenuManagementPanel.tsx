import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  Coffee,
  Eye,
  EyeOff,
  ImagePlus,
  Plus,
  Trash2,
  CheckCircle2,
  XCircle,
} from "lucide-react";
import { menuAdminApi, type MenuItemDto } from "./api";

export function MenuManagementPanel() {
  const qc = useQueryClient();
  const [selectedCat, setSelectedCat] = useState<string>("ALL");
  const [newCatName, setNewCatName] = useState("");
  const [showItemForm, setShowItemForm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [itemName, setItemName] = useState("");
  const [itemCategory, setItemCategory] = useState("");
  const [itemDesc, setItemDesc] = useState("");
  const [itemPrice, setItemPrice] = useState("");
  const [itemIsVeg, setItemIsVeg] = useState(true);
  const fileRefs = useRef<Record<string, HTMLInputElement | null>>({});

  const categoriesQuery = useQuery({
    queryKey: ["menu-admin", "categories"],
    queryFn: menuAdminApi.listCategories,
  });

  const itemsQuery = useQuery({
    queryKey: ["menu-admin", "items"],
    queryFn: menuAdminApi.listItems,
  });

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["menu-admin"] });
  };

  const createCatMut = useMutation({
    mutationFn: (name: string) => menuAdminApi.createCategory({ name }),
    onSuccess: () => {
      setNewCatName("");
      refresh();
    },
    onError: (err) => setFormError(err instanceof Error ? err.message : "Failed to create category."),
  });

  const createItemMut = useMutation({
    mutationFn: () =>
      menuAdminApi.createItem({
        category_id: itemCategory || categoriesQuery.data?.[0]?.id || "",
        name: itemName,
        description: itemDesc || undefined,
        price: itemPrice,
        is_veg: itemIsVeg,
        is_available: true,
        is_hidden: false,
      }),
    onSuccess: () => {
      setItemName("");
      setItemDesc("");
      setItemPrice("");
      setShowItemForm(false);
      setFormError(null);
      refresh();
    },
    onError: (err) => setFormError(err instanceof Error ? err.message : "Failed to create item."),
  });

  const toggleMut = useMutation({
    mutationFn: ({ id, patch }: { id: string; patch: Partial<MenuItemDto> }) =>
      menuAdminApi.updateItem(id, {
        is_available: patch.is_available,
        is_hidden: patch.is_hidden,
      }),
    onSuccess: refresh,
  });

  const archiveMut = useMutation({
    mutationFn: menuAdminApi.archiveItem,
    onSuccess: refresh,
  });

  const uploadImgMut = useMutation({
    mutationFn: ({ id, file }: { id: string; file: File }) => menuAdminApi.uploadImage(id, file),
    onSuccess: refresh,
    onError: (err) => setFormError(err instanceof Error ? err.message : "Image upload failed."),
  });

  const removeImgMut = useMutation({
    mutationFn: menuAdminApi.removeImage,
    onSuccess: refresh,
  });

  const categories = categoriesQuery.data ?? [];
  const items = (itemsQuery.data ?? []).filter(
    (item) => selectedCat === "ALL" || item.category_id === selectedCat
  );

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold">Menu Management</h2>
          <p className="text-sm text-[var(--color-roast)]/80">
            Tax-inclusive INR prices. Edits apply to future orders only; old orders retain snapshots.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            setShowItemForm((v) => !v);
            setFormError(null);
          }}
          className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--color-espresso)] px-4 py-2 text-sm font-semibold text-[var(--color-cream)] hover:bg-[var(--color-roast)]"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          Add Menu Item
        </button>
      </div>

      {formError && (
        <div role="alert" className="rounded-xl border border-[var(--color-berry)]/30 bg-[var(--color-berry)]/10 px-4 py-2.5 text-sm text-[var(--color-berry)]">
          {formError}
        </div>
      )}

      {/* Add Category Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (newCatName.trim()) createCatMut.mutate(newCatName.trim());
        }}
        className="flex flex-wrap gap-2 items-center"
      >
        <input
          type="text"
          value={newCatName}
          onChange={(e) => setNewCatName(e.target.value)}
          placeholder="New category name (e.g. Tea)"
          className="touch-target flex-1 min-w-[200px] rounded-xl border border-[var(--color-border-warm)] bg-white px-3.5 py-2 text-sm"
        />
        <button
          type="submit"
          disabled={createCatMut.isPending}
          className="touch-target rounded-xl border border-[var(--color-border-warm)] bg-white px-4 py-2 text-sm font-semibold hover:bg-[var(--color-latte)]"
        >
          Add Category
        </button>
      </form>

      {/* Category Filter Pills */}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => setSelectedCat("ALL")}
          className={`touch-target rounded-full px-4 py-1.5 text-sm font-semibold border ${
            selectedCat === "ALL"
              ? "bg-[var(--color-espresso)] text-[var(--color-cream)] border-[var(--color-espresso)]"
              : "bg-white border-[var(--color-border-warm)] hover:bg-[var(--color-latte)]"
          }`}
        >
          All ({itemsQuery.data?.length ?? 0})
        </button>
        {categories.map((cat) => (
          <button
            key={cat.id}
            type="button"
            onClick={() => setSelectedCat(cat.id)}
            className={`touch-target rounded-full px-4 py-1.5 text-sm font-semibold border ${
              selectedCat === cat.id
                ? "bg-[var(--color-espresso)] text-[var(--color-cream)] border-[var(--color-espresso)]"
                : "bg-white border-[var(--color-border-warm)] hover:bg-[var(--color-latte)]"
            }`}
          >
            {cat.name}
          </button>
        ))}
      </div>

      {/* Add Item Form */}
      {showItemForm && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createItemMut.mutate();
          }}
          className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-5 space-y-4"
        >
          <h3 className="font-bold text-base">New Menu Item</h3>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold mb-1">Item Name</label>
              <input
                required
                value={itemName}
                onChange={(e) => setItemName(e.target.value)}
                placeholder="Masala Chai"
                className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">Category</label>
              <select
                required
                value={itemCategory || categories[0]?.id || ""}
                onChange={(e) => setItemCategory(e.target.value)}
                className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm bg-white"
              >
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">Price (₹, tax-inclusive)</label>
              <input
                required
                type="number"
                step="0.01"
                min="1"
                value={itemPrice}
                onChange={(e) => setItemPrice(e.target.value)}
                placeholder="150.00"
                className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
              />
            </div>
            <div className="flex items-end gap-3 pb-2">
              <label className="inline-flex items-center gap-2 text-sm font-medium cursor-pointer">
                <input
                  type="checkbox"
                  checked={itemIsVeg}
                  onChange={(e) => setItemIsVeg(e.target.checked)}
                  className="h-4 w-4 accent-[var(--color-sage)]"
                />
                Vegetarian
              </label>
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Description</label>
            <textarea
              rows={2}
              value={itemDesc}
              onChange={(e) => setItemDesc(e.target.value)}
              placeholder="Short customer-facing description"
              className="w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowItemForm(false)}
              className="touch-target rounded-xl border border-[var(--color-border-warm)] px-4 py-2 text-sm font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={createItemMut.isPending}
              className="touch-target rounded-xl bg-[var(--color-caramel)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--color-caramel-dark)]"
            >
              {createItemMut.isPending ? "Saving..." : "Save Item"}
            </button>
          </div>
        </form>
      )}

      {/* Items List */}
      {itemsQuery.isLoading ? (
        <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-6 text-sm text-[var(--color-roast)]/70">
          Loading menu items...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[var(--color-border-warm)] bg-white p-8 text-center text-sm text-[var(--color-roast)]/75">
          No active menu items in this category yet.
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {items.map((item) => (
            <article
              key={item.id}
              className="flex gap-3 rounded-2xl border border-[var(--color-border-warm)] bg-white p-4"
            >
              <div className="shrink-0 flex flex-col items-center gap-1.5">
                {item.image_url ? (
                  <img
                    src={item.image_url}
                    alt={item.name}
                    className="h-20 w-20 rounded-xl object-cover border border-[var(--color-border-warm)]"
                  />
                ) : (
                  <div className="h-20 w-20 rounded-xl bg-[var(--color-latte)] flex items-center justify-center text-[var(--color-roast)]/50">
                    <Coffee className="h-6 w-6" aria-hidden="true" />
                  </div>
                )}
                <input
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  className="hidden"
                  ref={(el) => {
                    fileRefs.current[item.id] = el;
                  }}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) uploadImgMut.mutate({ id: item.id, file });
                    e.target.value = "";
                  }}
                />
                <div className="flex gap-1">
                  <button
                    type="button"
                    title="Upload / Replace image"
                    onClick={() => fileRefs.current[item.id]?.click()}
                    className="inline-flex items-center justify-center rounded-lg border border-[var(--color-border-warm)] p-1.5 text-xs hover:bg-[var(--color-latte)]"
                  >
                    <ImagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                  {item.image_url && (
                    <button
                      type="button"
                      title="Remove image"
                      onClick={() => removeImgMut.mutate(item.id)}
                      className="inline-flex items-center justify-center rounded-lg border border-[var(--color-border-warm)] p-1.5 text-xs text-[var(--color-berry)] hover:bg-[var(--color-berry)]/10"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>

              <div className="flex-1 min-w-0">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5">
                      <span
                        className={`inline-block h-2.5 w-2.5 rounded-sm border ${
                          item.is_veg
                            ? "border-[var(--color-sage)] bg-[var(--color-sage)]"
                            : "border-[var(--color-berry)] bg-[var(--color-berry)]"
                        }`}
                        title={item.is_veg ? "Veg" : "Non-Veg"}
                      />
                      <h3 className="font-bold text-base truncate">{item.name}</h3>
                    </div>
                    <p className="text-xs text-[var(--color-roast)]/70">{item.category_name}</p>
                  </div>
                  <span className="font-bold text-base whitespace-nowrap">₹{item.price}</span>
                </div>

                {item.description && (
                  <p className="mt-1 text-xs text-[var(--color-roast)]/80 line-clamp-2">
                    {item.description}
                  </p>
                )}

                <div className="mt-3 flex flex-wrap gap-1.5">
                  <button
                    type="button"
                    onClick={() =>
                      toggleMut.mutate({ id: item.id, patch: { is_available: !item.is_available } })
                    }
                    className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold border ${
                      item.is_available
                        ? "border-[var(--color-sage)]/40 bg-[var(--color-sage)]/10 text-[var(--color-sage)]"
                        : "border-[var(--color-berry)]/40 bg-[var(--color-berry)]/10 text-[var(--color-berry)]"
                    }`}
                  >
                    {item.is_available ? (
                      <>
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" /> In Stock
                      </>
                    ) : (
                      <>
                        <XCircle className="h-3.5 w-3.5" aria-hidden="true" /> Out of Stock
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={() =>
                      toggleMut.mutate({ id: item.id, patch: { is_hidden: !item.is_hidden } })
                    }
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--color-border-warm)] px-2.5 py-1 text-xs font-semibold hover:bg-[var(--color-latte)]"
                  >
                    {item.is_hidden ? (
                      <>
                        <EyeOff className="h-3.5 w-3.5" aria-hidden="true" /> Hidden
                      </>
                    ) : (
                      <>
                        <Eye className="h-3.5 w-3.5" aria-hidden="true" /> Visible
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={() => archiveMut.mutate(item.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--color-border-warm)] px-2.5 py-1 text-xs font-semibold text-[var(--color-roast)] hover:bg-[var(--color-berry)]/10 hover:text-[var(--color-berry)]"
                  >
                    <Archive className="h-3.5 w-3.5" aria-hidden="true" /> Archive
                  </button>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
