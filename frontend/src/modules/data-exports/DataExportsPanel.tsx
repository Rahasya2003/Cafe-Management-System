import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, FileSpreadsheet, FileText } from "lucide-react";
import { apiRequest, getStoredToken } from "@/shared/api/client";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(/\/$/, "");

export function DataExportsPanel() {
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [tableCode, setTableCode] = useState("");
  const [downloading, setDownloading] = useState<"csv" | "xlsx" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const qs = new URLSearchParams();
  if (startDate) qs.set("start_date", startDate);
  if (endDate) qs.set("end_date", endDate);
  if (tableCode) qs.set("table_code", tableCode);

  const previewQuery = useQuery({
    queryKey: ["exports", "preview", startDate, endDate, tableCode],
    queryFn: () =>
      apiRequest<{ order_item_rows: number; orders_rows: number; payment_rows: number }>(
        `/exports/preview?${qs.toString()}`
      ),
  });

  async function download(kind: "csv" | "xlsx") {
    setDownloading(kind);
    setError(null);
    try {
      const token = getStoredToken();
      const res = await fetch(`${API_BASE}/exports/${kind}?${qs.toString()}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error(`Export failed (${res.status}).`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `cafe_master_data.${kind}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed.");
    } finally {
      setDownloading(null);
    }
  }

  return (
    <section className="space-y-5 max-w-3xl">
      <div>
        <h2 className="text-xl font-bold flex items-center gap-2">
          <Download className="h-5 w-5 text-[var(--color-caramel)]" aria-hidden="true" />
          Data Export / Master Data
        </h2>
        <p className="text-sm text-[var(--color-roast)]/80">
          Owner-only exports with numeric money values, ISO UTC timestamps, and full order-item grain.
        </p>
      </div>

      <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-5 space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label className="block text-xs font-semibold mb-1">Start Date</label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">End Date</label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Table</label>
            <select
              value={tableCode}
              onChange={(e) => setTableCode(e.target.value)}
              className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm bg-white"
            >
              <option value="">All Tables</option>
              {Array.from({ length: 10 }, (_, i) => `T-${String(i + 1).padStart(2, "0")}`).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-3 gap-3 text-center">
          <div className="rounded-xl bg-[var(--color-cream)] p-3">
            <p className="text-xs text-[var(--color-roast)]/75">Item Rows</p>
            <p className="text-xl font-black">{previewQuery.data?.order_item_rows ?? "—"}</p>
          </div>
          <div className="rounded-xl bg-[var(--color-cream)] p-3">
            <p className="text-xs text-[var(--color-roast)]/75">Orders</p>
            <p className="text-xl font-black">{previewQuery.data?.orders_rows ?? "—"}</p>
          </div>
          <div className="rounded-xl bg-[var(--color-cream)] p-3">
            <p className="text-xs text-[var(--color-roast)]/75">Payments</p>
            <p className="text-xl font-black">{previewQuery.data?.payment_rows ?? "—"}</p>
          </div>
        </div>

        {error && (
          <div role="alert" className="rounded-xl bg-[var(--color-berry)]/10 px-3 py-2 text-sm text-[var(--color-berry)]">
            {error}
          </div>
        )}

        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            disabled={downloading !== null}
            onClick={() => void download("csv")}
            className="touch-target inline-flex items-center gap-2 rounded-xl border border-[var(--color-border-warm)] bg-white px-5 py-2.5 text-sm font-semibold hover:bg-[var(--color-latte)] disabled:opacity-60"
          >
            <FileText className="h-4 w-4" aria-hidden="true" />
            {downloading === "csv" ? "Exporting CSV..." : "Download UTF-8 CSV"}
          </button>
          <button
            type="button"
            disabled={downloading !== null}
            onClick={() => void download("xlsx")}
            className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--color-espresso)] px-5 py-2.5 text-sm font-semibold text-[var(--color-cream)] hover:bg-[var(--color-roast)] disabled:opacity-60"
          >
            <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />
            {downloading === "xlsx" ? "Building XLSX..." : "Download 6-Sheet Excel (.xlsx)"}
          </button>
        </div>

        <p className="text-xs text-[var(--color-roast)]/70">
          Excel sheets: <strong>Master_Order_Items</strong>, <strong>Orders_Summary</strong>,{" "}
          <strong>Payments</strong>, <strong>Table_Utilisation</strong>,{" "}
          <strong>Item_Performance</strong>, and <strong>Data_Dictionary</strong>.
        </p>
      </div>
    </section>
  );
}
