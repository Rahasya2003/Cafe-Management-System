import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, RefreshCw, X, AlertCircle, IndianRupee } from "lucide-react";
import { apiRequest, ApiClientError } from "@/shared/api/client";
import { menuAdminApi } from "@/modules/menu-management/api";

interface ManagerOrderRow {
  order_id: string;
  order_number: number;
  order_label: string;
  business_date: string;
  table_code: string;
  table_label: string;
  derived_status: string;
  payment_method: string;
  payment_status: string;
  bill_id: string | null;
  bill_number: string | null;
  total_amount: string;
  paid_amount: string;
  balance_due: string;
  amendment_count: number;
  pending_items_count: number;
  delivered_items_count: number;
  created_at: string;
}

export function ManagerOrdersPanel() {
  const qc = useQueryClient();
  const [amendOrder, setAmendOrder] = useState<ManagerOrderRow | null>(null);
  const [payOrder, setPayOrder] = useState<ManagerOrderRow | null>(null);
  const [payMethod, setPayMethod] = useState<"CASH" | "UPI_QR">("CASH");
  const [payRef, setPayRef] = useState("");
  const [selectedItemId, setSelectedItemId] = useState("");
  const [qty, setQty] = useState(1);
  const [notes, setNotes] = useState("");
  const [reason, setReason] = useState("Customer walk-up add-on");
  const [createAdditional, setCreateAdditional] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ordersQuery = useQuery({
    queryKey: ["orders", "manager"],
    queryFn: () => apiRequest<ManagerOrderRow[]>("/orders"),
    refetchInterval: 5000,
  });

  const menuQuery = useQuery({
    queryKey: ["menu-admin", "items"],
    queryFn: menuAdminApi.listItems,
    enabled: amendOrder !== null,
  });

  const amendMut = useMutation({
    mutationFn: () => {
      if (!amendOrder) throw new Error("No order selected");
      const itemId =
        selectedItemId ||
        menuQuery.data?.find((i) => i.is_available)?.id ||
        "";
      return apiRequest(`/orders/${amendOrder.order_id}/amendments`, {
        method: "POST",
        body: JSON.stringify({
          reason: reason.trim() || "Manager manual addition",
          notes: notes.trim() || undefined,
          create_additional_bill_if_paid: createAdditional,
          items: [{ menu_item_id: itemId, quantity: qty, modifier_ids: [], notes: notes.trim() || undefined }],
        }),
      });
    },
    onSuccess: () => {
      setAmendOrder(null);
      setNotes("");
      setQty(1);
      setCreateAdditional(false);
      setError(null);
      void qc.invalidateQueries({ queryKey: ["orders"] });
      void qc.invalidateQueries({ queryKey: ["kitchen"] });
    },
    onError: (err) => {
      setError(err instanceof ApiClientError ? err.message : "Could not add extra item.");
    },
  });

  const payMut = useMutation({
    mutationFn: () => {
      if (!payOrder || !payOrder.bill_id) throw new Error("No bill available.");
      return apiRequest(`/bills/${payOrder.bill_id}/payments`, {
        method: "POST",
        body: JSON.stringify({
          method: payMethod,
          amount: payOrder.balance_due,
          idempotency_key: crypto.randomUUID(),
          reference_code: payRef.trim() || undefined,
        }),
      });
    },
    onSuccess: () => {
      setPayOrder(null);
      setPayRef("");
      setError(null);
      void qc.invalidateQueries({ queryKey: ["orders"] });
      void qc.invalidateQueries({ queryKey: ["owner-analytics"] });
    },
    onError: (err) => {
      setError(err instanceof ApiClientError ? err.message : "Payment confirmation failed.");
    },
  });

  const orders = ordersQuery.data ?? [];
  const availableMenu = (menuQuery.data ?? []).filter((i) => i.is_available && !i.archived_at);

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold">Live Orders &amp; Add-ons</h2>
          <p className="text-sm text-[var(--color-roast)]/80">
            Track kitchen progress and add extra items as linked amendment tickets (keeps original order #).
          </p>
        </div>
        <button
          type="button"
          onClick={() => void ordersQuery.refetch()}
          className="touch-target inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-warm)] bg-white px-3 py-2 text-xs font-semibold hover:bg-[var(--color-latte)]"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh
        </button>
      </div>

      {ordersQuery.isLoading ? (
        <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-6 text-sm">
          Loading orders...
        </div>
      ) : orders.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[var(--color-border-warm)] bg-white p-8 text-center text-sm text-[var(--color-roast)]/75">
          No orders yet today. Scan a table QR code to place the first order.
        </div>
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-[var(--color-border-warm)] bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[var(--color-border-warm)] bg-[var(--color-latte)]/60 text-xs uppercase tracking-wide text-[var(--color-roast)]">
              <tr>
                <th className="px-4 py-3">Order</th>
                <th className="px-4 py-3">Table</th>
                <th className="px-4 py-3">Kitchen</th>
                <th className="px-4 py-3">Payment</th>
                <th className="px-4 py-3 text-right">Total</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--color-border-warm)]">
              {orders.map((o) => (
                <tr key={o.order_id} className="hover:bg-[var(--color-cream)]/60">
                  <td className="px-4 py-3">
                    <span className="font-bold">{o.order_label}</span>
                    {o.amendment_count > 0 && (
                      <span className="ml-2 rounded bg-[var(--color-caramel)]/15 px-1.5 py-0.5 text-[10px] font-bold text-[var(--color-caramel-dark)]">
                        +{o.amendment_count} add-on
                      </span>
                    )}
                    <div className="text-[11px] text-[var(--color-roast)]/70">
                      {new Date(o.created_at).toLocaleTimeString("en-IN", {
                        timeZone: "Asia/Kolkata",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </div>
                  </td>
                  <td className="px-4 py-3 font-medium">{o.table_code}</td>
                  <td className="px-4 py-3">
                    <span className="rounded-md bg-[var(--color-latte)] px-2 py-0.5 text-xs font-semibold">
                      {o.derived_status.replace("_", " ")}
                    </span>
                    <div className="text-[11px] text-[var(--color-roast)]/70 mt-0.5">
                      {o.delivered_items_count} done · {o.pending_items_count} pending
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <span className="text-xs font-semibold">
                      {o.payment_method === "UPI_QR" ? "UPI/QR" : "Cash"}
                    </span>
                    <div className="text-[11px] text-[var(--color-roast)]/75">
                      {o.payment_status}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right font-bold">
                    ₹{o.total_amount}
                    {Number(o.balance_due) > 0 && (
                      <div className="text-[11px] font-normal text-[var(--color-berry)]">
                        Due ₹{o.balance_due}
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right space-x-1.5 whitespace-nowrap">
                    {o.bill_id && Number(o.balance_due) > 0 && (
                      <button
                        type="button"
                        onClick={() => {
                          setPayOrder(o);
                          setPayMethod(o.payment_method === "UPI_QR" ? "UPI_QR" : "CASH");
                          setError(null);
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-[var(--color-sage)]/50 bg-[var(--color-sage)]/10 px-2.5 py-1.5 text-xs font-semibold text-[var(--color-sage)] hover:bg-[var(--color-sage)]/20"
                      >
                        <IndianRupee className="h-3.5 w-3.5" aria-hidden="true" />
                        Confirm Paid
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setAmendOrder(o);
                        setError(null);
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-[var(--color-border-warm)] px-2.5 py-1.5 text-xs font-semibold hover:bg-[var(--color-latte)]"
                    >
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      Add Item
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Payment Confirmation Modal */}
      {payOrder && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-40 flex items-center justify-center bg-black/45 p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              payMut.mutate();
            }}
            className="w-full max-w-sm rounded-2xl bg-white p-5 space-y-4"
          >
            <div className="flex items-start justify-between">
              <div>
                <h3 className="font-bold text-lg">Confirm Payment · {payOrder.order_label}</h3>
                <p className="text-xs text-[var(--color-roast)]/75">
                  Balance due: <strong>₹{payOrder.balance_due}</strong>
                </p>
              </div>
              <button type="button" onClick={() => setPayOrder(null)} className="p-1 rounded-lg hover:bg-[var(--color-latte)]">
                <X className="h-5 w-5" />
              </button>
            </div>
            {error && (
              <div role="alert" className="rounded-xl bg-[var(--color-berry)]/10 p-2.5 text-xs text-[var(--color-berry)]">
                {error}
              </div>
            )}
            <div className="grid grid-cols-2 gap-2">
              {(["CASH", "UPI_QR"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setPayMethod(m)}
                  className={`touch-target rounded-xl border text-xs font-semibold ${
                    payMethod === m ? "bg-[var(--color-espresso)] text-[var(--color-cream)] border-[var(--color-espresso)]" : "border-[var(--color-border-warm)]"
                  }`}
                >
                  {m === "CASH" ? "Cash Received" : "UPI Verified"}
                </button>
              ))}
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">UTR / Receipt Ref (optional)</label>
              <input
                type="text"
                value={payRef}
                onChange={(e) => setPayRef(e.target.value)}
                placeholder="e.g. UTR123456789"
                className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setPayOrder(null)} className="touch-target rounded-xl border border-[var(--color-border-warm)] px-4 py-2 text-xs font-semibold">
                Cancel
              </button>
              <button type="submit" disabled={payMut.isPending} className="touch-target rounded-xl bg-[var(--color-sage)] px-4 py-2 text-xs font-semibold text-white">
                {payMut.isPending ? "Saving..." : `Record ₹${payOrder.balance_due}`}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Amendment Modal */}
      {amendOrder && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-40 flex items-center justify-center bg-black/45 p-4"
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              amendMut.mutate();
            }}
            className="w-full max-w-md rounded-2xl bg-white p-5 space-y-4"
          >
            <div className="flex items-start justify-between">
              <div>
                <h3 className="font-bold text-lg">
                  Add Extra Item to {amendOrder.order_label}
                </h3>
                <p className="text-xs text-[var(--color-roast)]/75">
                  Table {amendOrder.table_code} · Sends a linked amendment ticket to the kitchen.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setAmendOrder(null)}
                className="p-1 rounded-lg hover:bg-[var(--color-latte)]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {error && (
              <div role="alert" className="flex items-start gap-2 rounded-xl bg-[var(--color-berry)]/10 p-3 text-xs text-[var(--color-berry)]">
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold mb-1">Menu Item</label>
              <select
                required
                value={selectedItemId || availableMenu[0]?.id || ""}
                onChange={(e) => setSelectedItemId(e.target.value)}
                className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm bg-white"
              >
                {availableMenu.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name} — ₹{item.price}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-semibold mb-1">Qty</label>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={qty}
                  onChange={(e) => setQty(Number(e.target.value))}
                  className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
                />
              </div>
              <div className="col-span-2">
                <label className="block text-xs font-semibold mb-1">Kitchen Note</label>
                <input
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Optional note"
                  className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold mb-1">Audit Reason</label>
              <input
                required
                type="text"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
              />
            </div>

            {amendOrder.payment_status === "PAID" && (
              <label className="flex items-start gap-2 rounded-xl bg-[var(--color-amber-warn)]/10 p-3 text-xs">
                <input
                  type="checkbox"
                  checked={createAdditional}
                  onChange={(e) => setCreateAdditional(e.target.checked)}
                  className="mt-0.5 h-4 w-4 accent-[var(--color-caramel)]"
                />
                <span>
                  Original bill is already <strong>PAID</strong>. Create a separate additional-charge bill (never silently modifies settled bill).
                </span>
              </label>
            )}

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAmendOrder(null)}
                className="touch-target rounded-xl border border-[var(--color-border-warm)] px-4 py-2 text-sm font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={amendMut.isPending}
                className="touch-target rounded-xl bg-[var(--color-caramel)] px-4 py-2 text-sm font-semibold text-white hover:bg-[var(--color-caramel-dark)] disabled:opacity-60"
              >
                {amendMut.isPending ? "Sending..." : "Send Amendment Ticket"}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
