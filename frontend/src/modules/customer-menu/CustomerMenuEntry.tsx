import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { AlertCircle, Coffee, Search, ShoppingBag, X } from "lucide-react";
import { apiRequest } from "@/shared/api/client";
import type { MenuItemDto } from "@/modules/menu-management/api";
import {
  CartDrawer,
  OrderConfirmationBanner,
  useTableCart,
  type CartModifier,
  type OrderConfirmation,
} from "@/modules/cart-checkout/CartDrawer";

interface PublicCategory {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  items: MenuItemDto[];
}

interface ResolvedMenu {
  table: { code: string; label: string; area: string };
  cafe: {
    name: string;
    currency: string;
    tax_mode: string;
    service_charge_bps: number;
    upi_mode: string;
  };
  categories: PublicCategory[];
}

export function CustomerMenuEntry() {
  const { token = "" } = useParams<{ token: string }>();
  const [data, setData] = useState<ResolvedMenu | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [vegOnly, setVegOnly] = useState(false);
  const [activeCat, setActiveCat] = useState<string>("ALL");
  const [selectedItem, setSelectedItem] = useState<MenuItemDto | null>(null);
  const [chosenModIds, setChosenModIds] = useState<Set<string>>(new Set());
  const [itemQty, setItemQty] = useState(1);
  const [itemNotes, setItemNotes] = useState("");
  const [modError, setModError] = useState<string | null>(null);
  const [cartOpen, setCartOpen] = useState(false);
  const [lastOrder, setLastOrder] = useState<OrderConfirmation | null>(null);

  const cart = useTableCart(token);

  useEffect(() => {
    if (!token) return;
    apiRequest<ResolvedMenu>(`/menu/${encodeURIComponent(token)}`)
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Invalid QR code."));
  }, [token]);

  function openItemSheet(item: MenuItemDto) {
    setSelectedItem(item);
    const defaults = new Set<string>();
    for (const grp of item.modifier_groups) {
      if (grp.is_required && grp.selection_type === "SINGLE" && grp.modifiers[0]) {
        defaults.add(grp.modifiers[0].id);
      }
    }
    setChosenModIds(defaults);
    setItemQty(1);
    setItemNotes("");
    setModError(null);
  }

  function toggleModifier(groupId: string, modId: string, selectionType: "SINGLE" | "MULTIPLE") {
    if (!selectedItem) return;
    const grp = selectedItem.modifier_groups.find((g) => g.id === groupId);
    if (!grp) return;
    setChosenModIds((prev) => {
      const next = new Set(prev);
      if (selectionType === "SINGLE") {
        for (const m of grp.modifiers) next.delete(m.id);
        next.add(modId);
      } else if (next.has(modId)) {
        next.delete(modId);
      } else {
        const currentCount = grp.modifiers.filter((m) => next.has(m.id)).length;
        if (currentCount < grp.max_select) next.add(modId);
      }
      return next;
    });
  }

  function addSelectedToCart() {
    if (!selectedItem) return;
    const selectedMods: CartModifier[] = [];
    for (const grp of selectedItem.modifier_groups) {
      const chosen = grp.modifiers.filter((m) => chosenModIds.has(m.id));
      if ((grp.is_required && chosen.length < 1) || chosen.length < grp.min_select) {
        setModError(`Please select ${Math.max(1, grp.min_select)} option(s) for ${grp.name}.`);
        return;
      }
      for (const m of chosen) {
        selectedMods.push({
          id: m.id,
          group: grp.name,
          name: m.name,
          price_delta: Number(m.price_delta),
        });
      }
    }
    const unitPrice =
      Number(selectedItem.price) + selectedMods.reduce((s, m) => s + m.price_delta, 0);
    cart.addItem({
      menu_item_id: selectedItem.id,
      name: selectedItem.name,
      unit_price: unitPrice,
      quantity: itemQty,
      modifiers: selectedMods,
      notes: itemNotes,
    });
    setSelectedItem(null);
  }

  const visibleCategories = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toLowerCase();
    return data.categories
      .filter((cat) => activeCat === "ALL" || cat.id === activeCat)
      .map((cat) => ({
        ...cat,
        items: cat.items.filter((item) => {
          if (vegOnly && !item.is_veg) return false;
          if (!q) return true;
          return (
            item.name.toLowerCase().includes(q) ||
            (item.description ?? "").toLowerCase().includes(q)
          );
        }),
      }))
      .filter((cat) => cat.items.length > 0);
  }, [data, search, vegOnly, activeCat]);

  if (error) {
    return (
      <main className="min-h-screen flex items-center justify-center p-6">
        <div className="max-w-sm rounded-2xl border border-[var(--color-border-warm)] bg-white p-6 text-center">
          <AlertCircle className="h-8 w-8 text-[var(--color-berry)] mx-auto mb-2" aria-hidden="true" />
          <h1 className="text-lg font-bold">Table QR Unavailable</h1>
          <p className="mt-1 text-sm text-[var(--color-roast)]/80">{error}</p>
        </div>
      </main>
    );
  }

  if (!data) {
    return (
      <main className="min-h-screen flex items-center justify-center p-6 text-sm text-[var(--color-roast)]/80">
        Loading your table menu...
      </main>
    );
  }

  return (
    <main className="min-h-screen max-w-2xl mx-auto px-4 py-5 pb-28">
      <header className="sticky top-0 z-10 -mx-4 px-4 pt-2 pb-3 bg-[var(--color-cream)]/95 backdrop-blur border-b border-[var(--color-border-warm)] mb-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--color-espresso)] text-[var(--color-cream)]">
              <Coffee className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h1 className="font-bold text-lg leading-tight">{data.cafe.name}</h1>
              <p className="text-xs text-[var(--color-roast)]/75">
                {data.table.label} ({data.table.code}) · {data.table.area}
              </p>
            </div>
          </div>
          <span className="rounded-full bg-[var(--color-latte)] px-3 py-1 text-[11px] font-semibold text-[var(--color-roast)]">
            Tax incl.
          </span>
        </div>

        <div className="mt-3 flex gap-2">
          <div className="relative flex-1">
            <Search
              className="h-4 w-4 absolute left-3 top-1/2 -translate-y-1/2 text-[var(--color-roast)]/50"
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search coffee, snacks..."
              className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] bg-white pl-9 pr-3 py-2 text-sm"
            />
          </div>
          <button
            type="button"
            onClick={() => setVegOnly((v) => !v)}
            className={`touch-target rounded-xl border px-3 text-xs font-semibold whitespace-nowrap ${
              vegOnly
                ? "border-[var(--color-sage)] bg-[var(--color-sage)]/10 text-[var(--color-sage)]"
                : "border-[var(--color-border-warm)] bg-white text-[var(--color-roast)]"
            }`}
          >
            Veg Only
          </button>
        </div>

        <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
          <button
            type="button"
            onClick={() => setActiveCat("ALL")}
            className={`rounded-full px-3.5 py-1.5 text-xs font-semibold border whitespace-nowrap ${
              activeCat === "ALL"
                ? "bg-[var(--color-espresso)] text-[var(--color-cream)] border-[var(--color-espresso)]"
                : "bg-white border-[var(--color-border-warm)]"
            }`}
          >
            All
          </button>
          {data.categories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => setActiveCat(cat.id)}
              className={`rounded-full px-3.5 py-1.5 text-xs font-semibold border whitespace-nowrap ${
                activeCat === cat.id
                  ? "bg-[var(--color-espresso)] text-[var(--color-cream)] border-[var(--color-espresso)]"
                  : "bg-white border-[var(--color-border-warm)]"
              }`}
            >
              {cat.name}
            </button>
          ))}
        </div>
      </header>

      {lastOrder && (
        <OrderConfirmationBanner confirmation={lastOrder} onDismiss={() => setLastOrder(null)} />
      )}

      {visibleCategories.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[var(--color-border-warm)] bg-white p-8 text-center text-sm text-[var(--color-roast)]/75">
          No menu items match your filters.
        </div>
      ) : (
        <div className="space-y-6">
          {visibleCategories.map((cat) => (
            <section key={cat.id} className="space-y-3">
              <div>
                <h2 className="text-lg font-bold">{cat.name}</h2>
                {cat.description && (
                  <p className="text-xs text-[var(--color-roast)]/70">{cat.description}</p>
                )}
              </div>
              <div className="grid gap-3">
                {cat.items.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    disabled={!item.is_available}
                    onClick={() => openItemSheet(item)}
                    className={`w-full text-left flex gap-3 rounded-2xl border border-[var(--color-border-warm)] bg-white p-3.5 transition ${
                      item.is_available
                        ? "hover:border-[var(--color-caramel)] active:scale-[0.99]"
                        : "opacity-60 cursor-not-allowed"
                    }`}
                  >
                    {item.image_url ? (
                      <img
                        src={item.image_url}
                        alt={item.name}
                        className="h-20 w-20 rounded-xl object-cover shrink-0 border border-[var(--color-border-warm)]"
                      />
                    ) : (
                      <div className="h-20 w-20 rounded-xl bg-[var(--color-latte)] shrink-0 flex items-center justify-center text-[var(--color-roast)]/40">
                        <Coffee className="h-6 w-6" aria-hidden="true" />
                      </div>
                    )}
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span
                            className={`inline-block h-2.5 w-2.5 rounded-sm ${
                              item.is_veg ? "bg-[var(--color-sage)]" : "bg-[var(--color-berry)]"
                            }`}
                          />
                          <h3 className="font-bold text-base">{item.name}</h3>
                        </div>
                        <span className="font-bold text-base whitespace-nowrap">₹{item.price}</span>
                      </div>
                      {item.description && (
                        <p className="mt-1 text-xs text-[var(--color-roast)]/80 line-clamp-2">
                          {item.description}
                        </p>
                      )}
                      <div className="mt-2 flex items-center justify-between gap-2">
                        {!item.is_available ? (
                          <span className="rounded-md bg-[var(--color-berry)]/10 px-2 py-0.5 text-[11px] font-semibold text-[var(--color-berry)]">
                            Unavailable
                          </span>
                        ) : (
                          <span className="text-[11px] font-semibold text-[var(--color-caramel-dark)]">
                            {item.modifier_groups.length > 0 ? "Customise & Add +" : "Add +"}
                          </span>
                        )}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      {/* Floating Cart Bar */}
      {cart.totalItems > 0 && (
        <div className="fixed bottom-4 left-0 right-0 z-20 px-4 flex justify-center">
          <button
            type="button"
            onClick={() => setCartOpen(true)}
            className="touch-target w-full max-w-md flex items-center justify-between rounded-2xl bg-[var(--color-espresso)] px-5 py-3.5 text-[var(--color-cream)] shadow-lg hover:bg-[var(--color-roast)]"
          >
            <span className="inline-flex items-center gap-2 font-semibold text-sm">
              <ShoppingBag className="h-4 w-4" aria-hidden="true" />
              {cart.totalItems} item{cart.totalItems === 1 ? "" : "s"}
            </span>
            <span className="font-bold text-sm">View Cart · ₹{cart.subtotal.toFixed(2)}</span>
          </button>
        </div>
      )}

      {/* Item Customiser Sheet */}
      {selectedItem && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-30 flex items-end sm:items-center justify-center bg-black/40 p-0 sm:p-4"
        >
          <div className="w-full max-w-md max-h-[90vh] flex flex-col rounded-t-3xl sm:rounded-2xl bg-white">
            <div className="flex items-start justify-between gap-2 px-5 pt-5 pb-3 border-b border-[var(--color-border-warm)]">
              <div>
                <h3 className="text-lg font-bold">{selectedItem.name}</h3>
                <p className="text-sm font-semibold text-[var(--color-caramel-dark)]">
                  ₹{selectedItem.price} (tax-inclusive)
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setSelectedItem(null)}
                className="touch-target rounded-xl hover:bg-[var(--color-latte)] flex items-center justify-center"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
              {selectedItem.description && (
                <p className="text-sm text-[var(--color-roast)]/85">{selectedItem.description}</p>
              )}
              {modError && (
                <p role="alert" className="text-xs font-semibold text-[var(--color-berry)]">
                  {modError}
                </p>
              )}
              {selectedItem.modifier_groups.map((grp) => (
                <div key={grp.id} className="space-y-2">
                  <p className="text-sm font-semibold">
                    {grp.name}{" "}
                    <span className="text-xs font-normal text-[var(--color-roast)]/70">
                      ({grp.is_required ? "Required" : "Optional"})
                    </span>
                  </p>
                  <div className="space-y-1.5">
                    {grp.modifiers.map((mod) => {
                      const active = chosenModIds.has(mod.id);
                      return (
                        <button
                          key={mod.id}
                          type="button"
                          disabled={!mod.is_available}
                          onClick={() => toggleModifier(grp.id, mod.id, grp.selection_type)}
                          className={`w-full flex items-center justify-between text-sm rounded-xl border px-3 py-2.5 ${
                            active
                              ? "border-[var(--color-espresso)] bg-[var(--color-latte)] font-semibold"
                              : "border-[var(--color-border-warm)] bg-white"
                          } ${!mod.is_available ? "opacity-50" : ""}`}
                        >
                          <span>{mod.name}</span>
                          <span>
                            {Number(mod.price_delta) > 0 ? `+₹${mod.price_delta}` : "Included"}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}

              <div>
                <label className="block text-xs font-semibold mb-1">Kitchen Notes (optional)</label>
                <input
                  type="text"
                  value={itemNotes}
                  onChange={(e) => setItemNotes(e.target.value)}
                  placeholder="Extra hot, no ice..."
                  className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div className="flex items-center gap-3 px-5 py-4 border-t border-[var(--color-border-warm)]">
              <div className="flex items-center gap-2 rounded-xl border border-[var(--color-border-warm)] px-2 py-1">
                <button
                  type="button"
                  onClick={() => setItemQty((q) => Math.max(1, q - 1))}
                  className="h-8 w-8 font-bold"
                >
                  −
                </button>
                <span className="w-5 text-center font-bold text-sm">{itemQty}</span>
                <button
                  type="button"
                  onClick={() => setItemQty((q) => Math.min(20, q + 1))}
                  className="h-8 w-8 font-bold"
                >
                  +
                </button>
              </div>
              <button
                type="button"
                onClick={addSelectedToCart}
                className="touch-target flex-1 rounded-xl bg-[var(--color-caramel)] py-3 font-semibold text-white hover:bg-[var(--color-caramel-dark)]"
              >
                Add to Cart
              </button>
            </div>
          </div>
        </div>
      )}

      <CartDrawer
        open={cartOpen}
        onClose={() => setCartOpen(false)}
        tableToken={token}
        tableLabel={data.table.label}
        serviceChargeBps={data.cafe.service_charge_bps}
        items={cart.items}
        subtotal={cart.subtotal}
        onUpdateQty={cart.updateQty}
        onRemove={cart.removeItem}
        onOrderCreated={(conf) => {
          cart.clear();
          setCartOpen(false);
          setLastOrder(conf);
        }}
      />
    </main>
  );
}
