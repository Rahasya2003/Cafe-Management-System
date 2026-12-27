import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, RefreshCw, CheckCircle2, ChefHat, AlertTriangle } from "lucide-react";
import { apiRequest } from "@/shared/api/client";

interface KdsItem {
  id: string;
  item_name: string;
  quantity: number;
  modifiers: { group: string; name: string; price_delta: string }[];
  notes: string | null;
  status: "NEW" | "IN_PROGRESS" | "READY" | "DELIVERED" | "CANCELLED";
  amendment_flag: boolean;
}

interface KdsTicket {
  ticket_id: string;
  ticket_type: "ORDER" | "AMENDMENT";
  order_id: string;
  order_number: number;
  order_label: string;
  amendment_seq: number | null;
  table_code: string;
  table_label: string;
  derived_status: string;
  customer_notes: string | null;
  created_at: string;
  pending_items: KdsItem[];
  delivered_items: KdsItem[];
  cancelled_items: KdsItem[];
}

function nextActionFor(status: KdsItem["status"]): { target: KdsItem["status"]; label: string } | null {
  if (status === "NEW") return { target: "IN_PROGRESS", label: "Start" };
  if (status === "IN_PROGRESS") return { target: "READY", label: "Ready" };
  if (status === "READY") return { target: "DELIVERED", label: "Deliver" };
  return null;
}

function elapsedMinutes(iso: string, nowMs: number): number {
  return Math.max(0, Math.floor((nowMs - new Date(iso).getTime()) / 60000));
}

export function KitchenDisplayPanel() {
  const qc = useQueryClient();
  const [showCompleted, setShowCompleted] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const t = setInterval(() => setNowMs(Date.now()), 15000);
    return () => clearInterval(t);
  }, []);

  const queueQuery = useQuery({
    queryKey: ["kitchen", "queue", showCompleted],
    queryFn: () =>
      apiRequest<KdsTicket[]>(`/kitchen/queue?include_completed=${showCompleted}`),
    refetchInterval: 4000, // polling fallback for serverless Lambda / reconnect recovery
  });

  const statusMut = useMutation({
    mutationFn: ({ itemId, status }: { itemId: string; status: KdsItem["status"] }) =>
      apiRequest(`/kitchen/items/${itemId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      }),
    onSuccess: () => {
      setError(null);
      void qc.invalidateQueries({ queryKey: ["kitchen", "queue"] });
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Status update failed."),
  });

  const tickets = queueQuery.data ?? [];

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ChefHat className="h-5 w-5 text-[var(--color-caramel)]" aria-hidden="true" />
          <p className="text-sm text-[var(--color-roast)]/80">
            Sorted oldest-first by Order # / creation time (table is secondary).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs font-semibold cursor-pointer">
            <input
              type="checkbox"
              checked={showCompleted}
              onChange={(e) => setShowCompleted(e.target.checked)}
              className="h-4 w-4 accent-[var(--color-espresso)]"
            />
            Show completed
          </label>
          <button
            type="button"
            onClick={() => void queueQuery.refetch()}
            className="touch-target inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-warm)] bg-white px-3 py-1.5 text-xs font-semibold hover:bg-[var(--color-latte)]"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-xl bg-[var(--color-berry)]/10 px-4 py-2.5 text-sm text-[var(--color-berry)]">
          {error}
        </div>
      )}

      {queueQuery.isError && (
        <div role="alert" className="flex items-center gap-2 rounded-xl border border-[var(--color-amber-warn)]/40 bg-[var(--color-amber-warn)]/10 px-4 py-2.5 text-sm text-[var(--color-amber-warn)]">
          <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Connection issue — retrying automatically every 4 seconds.</span>
        </div>
      )}

      {queueQuery.isLoading ? (
        <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-8 text-center text-sm">
          Loading kitchen queue...
        </div>
      ) : tickets.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-[var(--color-border-warm)] bg-white p-10 text-center">
          <CheckCircle2 className="h-8 w-8 text-[var(--color-sage)] mx-auto mb-2" aria-hidden="true" />
          <p className="font-semibold">All caught up!</p>
          <p className="text-xs text-[var(--color-roast)]/70 mt-1">
            New QR orders and manager add-ons will appear here automatically.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {tickets.map((ticket) => {
            const mins = elapsedMinutes(ticket.created_at, nowMs);
            const timerStyle =
              mins >= 15
                ? "border-[var(--color-berry)]/40 bg-[var(--color-berry)]/10 text-[var(--color-berry)]"
                : mins >= 10
                  ? "border-[var(--color-amber-warn)]/40 bg-[var(--color-amber-warn)]/10 text-[var(--color-amber-warn)]"
                  : "border-[var(--color-sage)]/40 bg-[var(--color-sage)]/10 text-[var(--color-sage)]";
            const timerLabel = mins >= 15 ? "Overdue" : mins >= 10 ? "Aging" : "On track";

            return (
              <article
                key={ticket.ticket_id}
                className={`rounded-2xl border bg-white p-4 flex flex-col gap-3 shadow-xs ${
                  ticket.ticket_type === "AMENDMENT"
                    ? "border-[var(--color-caramel)]"
                    : "border-[var(--color-border-warm)]"
                }`}
              >
                {/* Header: Order # PRIMARY, Table SECONDARY */}
                <div className="flex items-start justify-between gap-2 border-b border-[var(--color-border-warm)] pb-2.5">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-2xl font-black tracking-tight text-[var(--color-espresso)]">
                        {ticket.order_label}
                      </span>
                      {ticket.ticket_type === "AMENDMENT" && (
                        <span className="rounded-md bg-[var(--color-caramel)]/15 px-2 py-0.5 text-[10px] font-bold uppercase text-[var(--color-caramel-dark)]">
                          Added Item
                        </span>
                      )}
                    </div>
                    <p className="text-xs font-medium text-[var(--color-roast)]/75 mt-0.5">
                      Table {ticket.table_code} ·{" "}
                      {new Date(ticket.created_at).toLocaleTimeString("en-IN", {
                        timeZone: "Asia/Kolkata",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </p>
                  </div>

                  <span
                    className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-bold whitespace-nowrap ${timerStyle}`}
                  >
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    {mins}m · {timerLabel}
                  </span>
                </div>

                {ticket.customer_notes && (
                  <p className="rounded-lg bg-[var(--color-latte)] px-3 py-1.5 text-xs italic">
                    Note: {ticket.customer_notes}
                  </p>
                )}

                {/* Pending / In Progress / Ready group */}
                {ticket.pending_items.length > 0 && (
                  <div className="space-y-2">
                    <p className="text-[11px] font-bold uppercase tracking-wide text-[var(--color-roast)]/70">
                      Pending / In Progress ({ticket.pending_items.length})
                    </p>
                    {ticket.pending_items.map((item) => {
                      const next = nextActionFor(item.status);
                      return (
                        <div
                          key={item.id}
                          className="rounded-xl border border-[var(--color-border-warm)] p-2.5 flex items-start justify-between gap-2"
                        >
                          <div className="min-w-0">
                            <p className="font-bold text-sm">
                              {item.quantity}× {item.item_name}
                            </p>
                            {item.modifiers.length > 0 && (
                              <p className="text-xs text-[var(--color-roast)]/75">
                                {item.modifiers.map((m) => m.name).join(", ")}
                              </p>
                            )}
                            {item.notes && (
                              <p className="text-xs italic text-[var(--color-caramel-dark)]">
                                “{item.notes}”
                              </p>
                            )}
                            <span className="mt-1 inline-block rounded bg-[var(--color-latte)] px-1.5 py-0.5 text-[10px] font-bold">
                              {item.status.replace("_", " ")}
                            </span>
                          </div>
                          {next && (
                            <button
                              type="button"
                              disabled={statusMut.isPending}
                              onClick={() =>
                                statusMut.mutate({ itemId: item.id, status: next.target })
                              }
                              className="touch-target shrink-0 rounded-xl bg-[var(--color-espresso)] px-3 py-2 text-xs font-bold text-[var(--color-cream)] hover:bg-[var(--color-caramel)] disabled:opacity-60"
                            >
                              {next.label}
                            </button>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Delivered group (clearly separated per PDF partial-delivery rule) */}
                {ticket.delivered_items.length > 0 && (
                  <div className="space-y-1.5 border-t border-[var(--color-border-warm)] pt-2">
                    <p className="text-[11px] font-bold uppercase tracking-wide text-[var(--color-sage)]">
                      Delivered ({ticket.delivered_items.length})
                    </p>
                    {ticket.delivered_items.map((item) => (
                      <div
                        key={item.id}
                        className="flex items-center justify-between text-xs text-[var(--color-roast)]/70 line-through"
                      >
                        <span>
                          {item.quantity}× {item.item_name}
                        </span>
                        <span className="no-underline font-semibold text-[var(--color-sage)]">
                          Done
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
