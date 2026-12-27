import { useEffect, useMemo, useState } from "react";
import { ShoppingBag, Trash2, Plus, Minus, CheckCircle2, AlertCircle, X } from "lucide-react";
import { apiRequest, ApiClientError } from "@/shared/api/client";

export interface CartModifier {
  id: string;
  group: string;
  name: string;
  price_delta: number;
}

export interface CartItem {
  key: string;
  menu_item_id: string;
  name: string;
  unit_price: number; // base + modifiers (tax-inclusive)
  quantity: number;
  modifiers: CartModifier[];
  notes: string;
}

export interface OrderConfirmation {
  order_id: string;
  order_number: number;
  order_label: string;
  business_date: string;
  table_code: string;
  table_label: string;
  derived_status: string;
  payment_method: "UPI_QR" | "CASH";
  payment_status: string;
  bill_number: string;
  subtotal_amount: string;
  tax_amount: string;
  cgst_amount: string;
  sgst_amount: string;
  service_charge: string;
  total_amount: string;
  guest_view_token: string | null;
  created_at: string;
}

export function useTableCart(tableToken: string) {
  const storageKey = `cafe_cart_${tableToken.slice(0, 12)}`;
  const [items, setItems] = useState<CartItem[]>(() => {
    try {
      const raw = localStorage.getItem(storageKey);
      return raw ? (JSON.parse(raw) as CartItem[]) : [];
    } catch {
      return [];
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(items));
    } catch {
      // ignore quota errors
    }
  }, [items, storageKey]);

  const totalItems = useMemo(() => items.reduce((s, i) => s + i.quantity, 0), [items]);
  const subtotal = useMemo(
    () => items.reduce((s, i) => s + i.unit_price * i.quantity, 0),
    [items]
  );

  function addItem(entry: Omit<CartItem, "key">) {
    const modKey = entry.modifiers
      .map((m) => m.id)
      .sort()
      .join(",");
    const key = `${entry.menu_item_id}|${modKey}|${entry.notes.trim()}`;
    setItems((prev) => {
      const existing = prev.find((i) => i.key === key);
      if (existing) {
        return prev.map((i) =>
          i.key === key ? { ...i, quantity: Math.min(50, i.quantity + entry.quantity) } : i
        );
      }
      return [...prev, { ...entry, key }];
    });
  }

  function updateQty(key: string, delta: number) {
    setItems((prev) =>
      prev
        .map((i) => (i.key === key ? { ...i, quantity: i.quantity + delta } : i))
        .filter((i) => i.quantity > 0)
    );
  }

  function removeItem(key: string) {
    setItems((prev) => prev.filter((i) => i.key !== key));
  }

  function clear() {
    setItems([]);
  }

  return { items, totalItems, subtotal, addItem, updateQty, removeItem, clear };
}

export function CartDrawer({
  open,
  onClose,
  tableToken,
  tableLabel,
  serviceChargeBps,
  items,
  subtotal,
  onUpdateQty,
  onRemove,
  onOrderCreated,
}: {
  open: boolean;
  onClose: () => void;
  tableToken: string;
  tableLabel: string;
  serviceChargeBps: number;
  items: CartItem[];
  subtotal: number;
  onUpdateQty: (key: string, delta: number) => void;
  onRemove: (key: string) => void;
  onOrderCreated: (conf: OrderConfirmation) => void;
}) {
  const [paymentMethod, setPaymentMethod] = useState<"UPI_QR" | "CASH">("UPI_QR");
  const [customerNotes, setCustomerNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [idempotencyKey, setIdempotencyKey] = useState(() => crypto.randomUUID());

  if (!open) return null;

  const serviceCharge = Number(((subtotal * serviceChargeBps) / 10000).toFixed(2));
  const estTotal = Number((subtotal + serviceCharge).toFixed(2));

  async function submitOrder() {
    setError(null);
    setSubmitting(true);
    try {
      const confirmation = await apiRequest<OrderConfirmation>(
        `/menu/${encodeURIComponent(tableToken)}/orders`,
        {
          method: "POST",
          body: JSON.stringify({
            idempotency_key: idempotencyKey,
            payment_method: paymentMethod,
            customer_notes: customerNotes.trim() || undefined,
            items: items.map((i) => ({
              menu_item_id: i.menu_item_id,
              quantity: i.quantity,
              modifier_ids: i.modifiers.map((m) => m.id),
              notes: i.notes.trim() || undefined,
            })),
          }),
        }
      );
      setIdempotencyKey(crypto.randomUUID());
      setCustomerNotes("");
      onOrderCreated(confirmation);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("Could not place order. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Your Cart"
      className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-black/45 p-0 sm:p-4"
    >
      <div className="w-full max-w-md max-h-[90vh] flex flex-col rounded-t-3xl sm:rounded-2xl bg-white">
        <div className="flex items-center justify-between border-b border-[var(--color-border-warm)] px-5 py-4">
          <div className="flex items-center gap-2">
            <ShoppingBag className="h-5 w-5 text-[var(--color-caramel)]" aria-hidden="true" />
            <h2 className="font-bold text-lg">Your Order · {tableLabel}</h2>
          </div>
          <button
            type="button"
            aria-label="Close cart"
            onClick={onClose}
            className="touch-target rounded-xl hover:bg-[var(--color-latte)] flex items-center justify-center"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-xl bg-[var(--color-berry)]/10 p-3 text-sm text-[var(--color-berry)]">
              <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          {items.length === 0 ? (
            <p className="text-center text-sm text-[var(--color-roast)]/75 py-8">
              Your cart is empty. Add items from the menu to place an order.
            </p>
          ) : (
            <div className="space-y-3">
              {items.map((item) => (
                <div
                  key={item.key}
                  className="rounded-xl border border-[var(--color-border-warm)] p-3 flex items-start justify-between gap-3"
                >
                  <div className="min-w-0">
                    <p className="font-semibold text-sm">{item.name}</p>
                    {item.modifiers.length > 0 && (
                      <p className="text-xs text-[var(--color-roast)]/70">
                        {item.modifiers.map((m) => m.name).join(", ")}
                      </p>
                    )}
                    {item.notes && (
                      <p className="text-xs italic text-[var(--color-roast)]/70">“{item.notes}”</p>
                    )}
                    <p className="mt-1 text-sm font-bold">
                      ₹{(item.unit_price * item.quantity).toFixed(2)}
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      aria-label="Decrease quantity"
                      onClick={() => onUpdateQty(item.key, -1)}
                      className="h-8 w-8 rounded-lg border border-[var(--color-border-warm)] flex items-center justify-center hover:bg-[var(--color-latte)]"
                    >
                      <Minus className="h-3.5 w-3.5" />
                    </button>
                    <span className="w-6 text-center text-sm font-bold">{item.quantity}</span>
                    <button
                      type="button"
                      aria-label="Increase quantity"
                      onClick={() => onUpdateQty(item.key, 1)}
                      className="h-8 w-8 rounded-lg border border-[var(--color-border-warm)] flex items-center justify-center hover:bg-[var(--color-latte)]"
                    >
                      <Plus className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      aria-label="Remove item"
                      onClick={() => onRemove(item.key)}
                      className="h-8 w-8 rounded-lg text-[var(--color-berry)] flex items-center justify-center hover:bg-[var(--color-berry)]/10"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}

              <div>
                <label className="block text-xs font-semibold mb-1">Order Notes (optional)</label>
                <textarea
                  rows={2}
                  value={customerNotes}
                  onChange={(e) => setCustomerNotes(e.target.value)}
                  placeholder="Less sugar, bring together..."
                  className="w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
                />
              </div>

              <div className="space-y-2">
                <p className="text-xs font-semibold">Choose Payment Method</p>
                <div className="grid grid-cols-2 gap-2">
                  {(["UPI_QR", "CASH"] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setPaymentMethod(mode)}
                      className={`touch-target rounded-xl border px-3 py-2.5 text-sm font-semibold ${
                        paymentMethod === mode
                          ? "border-[var(--color-espresso)] bg-[var(--color-espresso)] text-[var(--color-cream)]"
                          : "border-[var(--color-border-warm)] bg-white"
                      }`}
                    >
                      {mode === "UPI_QR" ? "UPI / QR" : "Cash at Counter"}
                    </button>
                  ))}
                </div>
                <p className="text-[11px] text-[var(--color-roast)]/75">
                  {paymentMethod === "UPI_QR"
                    ? "Your bill stays Unpaid until payment is verified by Razorpay webhook or cafe staff."
                    : "Your order goes to the kitchen as Cash Due (Unpaid) until staff confirms receipt."}
                </p>
              </div>
            </div>
          )}
        </div>

        {items.length > 0 && (
          <div className="border-t border-[var(--color-border-warm)] px-5 py-4 space-y-3 bg-[var(--color-cream)]/60 rounded-b-2xl">
            <div className="space-y-1 text-sm">
              <div className="flex justify-between">
                <span>Subtotal (GST inclusive)</span>
                <span>₹{subtotal.toFixed(2)}</span>
              </div>
              {serviceChargeBps > 0 && (
                <div className="flex justify-between text-xs text-[var(--color-roast)]/80">
                  <span>Service Charge ({(serviceChargeBps / 100).toFixed(1)}%)</span>
                  <span>₹{serviceCharge.toFixed(2)}</span>
                </div>
              )}
              <div className="flex justify-between font-bold text-base pt-1 border-t border-[var(--color-border-warm)]">
                <span>Total (recalculated on server)</span>
                <span>₹{estTotal.toFixed(2)}</span>
              </div>
            </div>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void submitOrder()}
              className="touch-target w-full rounded-xl bg-[var(--color-caramel)] py-3 font-semibold text-white hover:bg-[var(--color-caramel-dark)] disabled:opacity-60"
            >
              {submitting ? "Placing Order..." : `Place Order · ₹${estTotal.toFixed(2)}`}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export function OrderConfirmationBanner({
  confirmation,
  onDismiss,
}: {
  confirmation: OrderConfirmation;
  onDismiss: () => void;
}) {
  return (
    <div className="rounded-2xl border border-[var(--color-sage)]/40 bg-[var(--color-sage)]/10 p-4 space-y-1.5 mb-4">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2 text-[var(--color-sage)] font-bold">
          <CheckCircle2 className="h-5 w-5 shrink-0" aria-hidden="true" />
          <span>Order {confirmation.order_label} Placed!</span>
        </div>
        <button
          type="button"
          onClick={onDismiss}
          className="text-xs font-semibold text-[var(--color-roast)]/70 hover:underline"
        >
          Dismiss
        </button>
      </div>
      <p className="text-xs text-[var(--color-roast)]/90">
        {confirmation.table_label} ({confirmation.table_code}) · Status:{" "}
        <strong>{confirmation.derived_status}</strong> · Payment:{" "}
        <strong>
          {confirmation.payment_method === "UPI_QR" ? "UPI/QR" : "Cash"} ({confirmation.payment_status})
        </strong>
      </p>
      <p className="text-xs text-[var(--color-roast)]/80">
        Total: <strong>₹{confirmation.total_amount}</strong> (GST ₹{confirmation.tax_amount} incl. — CGST ₹
        {confirmation.cgst_amount} + SGST ₹{confirmation.sgst_amount})
      </p>
    </div>
  );
}
