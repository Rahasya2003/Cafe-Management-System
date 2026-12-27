import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Check, QrCode, RefreshCw, DoorOpen, CheckCircle2 } from "lucide-react";
import { apiRequest } from "@/shared/api/client";

interface TableDto {
  id: string;
  code: string;
  label: string;
  area: string;
  capacity: number;
  is_active: boolean;
  qr_version: number;
  qr_token_prefix: string;
  qr_url: string | null;
  open_session_id: string | null;
  occupied_from: string | null;
  occupancy_status: "AVAILABLE" | "OCCUPIED";
}

export function TablesQrPanel({ isOwner }: { isOwner: boolean }) {
  const qc = useQueryClient();
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const tablesQuery = useQuery({
    queryKey: ["tables"],
    queryFn: () => apiRequest<TableDto[]>("/tables"),
  });

  const refresh = () => void qc.invalidateQueries({ queryKey: ["tables"] });

  const occupyMut = useMutation({
    mutationFn: (tableId: string) =>
      apiRequest(`/tables/${tableId}/occupy`, {
        method: "POST",
        body: JSON.stringify({}),
      }),
    onSuccess: refresh,
  });

  const clearMut = useMutation({
    mutationFn: (tableId: string) =>
      apiRequest(`/tables/${tableId}/clear`, { method: "POST" }),
    onSuccess: refresh,
  });

  const rotateMut = useMutation({
    mutationFn: (tableId: string) =>
      apiRequest(`/tables/${tableId}/rotate-qr`, { method: "POST" }),
    onSuccess: refresh,
  });

  async function copyLink(table: TableDto) {
    if (!table.qr_url) return;
    await navigator.clipboard.writeText(table.qr_url);
    setCopiedId(table.id);
    setTimeout(() => setCopiedId(null), 1800);
  }

  return (
    <section className="space-y-4">
      <div>
        <h2 className="text-xl font-bold">Tables &amp; QR Codes</h2>
        <p className="text-sm text-[var(--color-roast)]/80">
          Staff explicitly mark tables Occupied and Cleared for accurate table-utilisation analytics.
        </p>
      </div>

      {tablesQuery.isLoading ? (
        <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-6 text-sm">
          Loading tables...
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {(tablesQuery.data ?? []).map((t) => {
            const occupied = t.occupancy_status === "OCCUPIED";
            return (
              <article
                key={t.id}
                className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-4 space-y-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-bold text-lg">{t.code}</h3>
                    <p className="text-xs text-[var(--color-roast)]/75">
                      {t.label} · {t.area} · {t.capacity} seats
                    </p>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold border ${
                      occupied
                        ? "border-[var(--color-amber-warn)]/40 bg-[var(--color-amber-warn)]/10 text-[var(--color-amber-warn)]"
                        : "border-[var(--color-sage)]/40 bg-[var(--color-sage)]/10 text-[var(--color-sage)]"
                    }`}
                  >
                    {occupied ? "Occupied" : "Available"}
                  </span>
                </div>

                {occupied && t.occupied_from && (
                  <p className="text-xs text-[var(--color-roast)]/75">
                    Occupied since{" "}
                    {new Date(t.occupied_from).toLocaleTimeString("en-IN", {
                      timeZone: "Asia/Kolkata",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </p>
                )}

                <div className="flex flex-wrap gap-2">
                  {occupied ? (
                    <button
                      type="button"
                      onClick={() => clearMut.mutate(t.id)}
                      className="touch-target flex-1 inline-flex items-center justify-center gap-1.5 rounded-xl border border-[var(--color-sage)]/50 bg-[var(--color-sage)]/10 px-3 py-2 text-xs font-semibold text-[var(--color-sage)] hover:bg-[var(--color-sage)]/20"
                    >
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                      Clear Table
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => occupyMut.mutate(t.id)}
                      className="touch-target flex-1 inline-flex items-center justify-center gap-1.5 rounded-xl bg-[var(--color-espresso)] px-3 py-2 text-xs font-semibold text-[var(--color-cream)] hover:bg-[var(--color-roast)]"
                    >
                      <DoorOpen className="h-4 w-4" aria-hidden="true" />
                      Mark Occupied
                    </button>
                  )}

                  {isOwner && t.qr_url && (
                    <>
                      <button
                        type="button"
                        onClick={() => void copyLink(t)}
                        className="touch-target inline-flex items-center justify-center gap-1 rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-xs font-semibold hover:bg-[var(--color-latte)]"
                        title="Copy QR Menu URL"
                      >
                        {copiedId === t.id ? (
                          <Check className="h-4 w-4 text-[var(--color-sage)]" aria-hidden="true" />
                        ) : (
                          <Copy className="h-4 w-4" aria-hidden="true" />
                        )}
                        QR
                      </button>
                      <button
                        type="button"
                        onClick={() => rotateMut.mutate(t.id)}
                        className="touch-target inline-flex items-center justify-center gap-1 rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-xs font-semibold hover:bg-[var(--color-berry)]/10 hover:text-[var(--color-berry)]"
                        title={`Rotate QR token (v${t.qr_version})`}
                      >
                        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </>
                  )}
                </div>

                {isOwner && (
                  <p className="flex items-center gap-1 text-[11px] text-[var(--color-roast)]/60">
                    <QrCode className="h-3 w-3" aria-hidden="true" />
                    Token v{t.qr_version} ({t.qr_token_prefix}…)
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
