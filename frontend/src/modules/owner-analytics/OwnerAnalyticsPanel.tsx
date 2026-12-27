import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { BarChart3, Clock, AlertCircle } from "lucide-react";
import { apiRequest } from "@/shared/api/client";

interface AnalyticsResponse {
  range: { preset: string; start_date: string; end_date: string; timezone: string };
  kpis: {
    gross_sales: number;
    net_sales: number;
    total_orders: number;
    average_order_value: number;
    paid_amount: number;
    unpaid_amount: number;
    discounts: number;
    refunds: number;
    cash_total: number;
    upi_total: number;
    payment_completion_rate_pct: number;
    cancelled_orders: number;
    overdue_orders: number;
  };
  top_items: { item_name: string; category: string; quantity: number; order_count: number; sales: number; share_pct: number }[];
  item_pairs: { item_a: string; item_b: string; count: number }[];
  peak_hours: { hour: number; orders: number }[];
  table_utilisation: {
    table_code: string;
    table_label: string;
    orders: number;
    turns: number;
    occupied_minutes: number;
    ongoing: boolean;
    utilisation_pct: number;
    is_estimate: boolean;
    sales: number;
  }[];
  utilisation_note: string;
  timings: {
    avg_to_first_action_min: number | null;
    median_to_first_action_min: number | null;
    avg_to_ready_min: number | null;
    median_to_ready_min: number | null;
    avg_to_delivered_min: number | null;
    median_to_delivered_min: number | null;
  };
  metric_definitions: Record<string, string>;
}

export function OwnerAnalyticsPanel() {
  const [preset, setPreset] = useState("7d");
  const [tableFilter, setTableFilter] = useState("");

  const query = useQuery({
    queryKey: ["owner-analytics", preset, tableFilter],
    queryFn: () => {
      const qs = new URLSearchParams({ preset });
      if (tableFilter) qs.set("table_code", tableFilter);
      return apiRequest<AnalyticsResponse>(`/analytics/overview?${qs.toString()}`);
    },
  });

  const data = query.data;

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold flex items-center gap-2">
            <BarChart3 className="h-5 w-5 text-[var(--color-caramel)]" aria-hidden="true" />
            Owner Analytics
          </h2>
          <p className="text-sm text-[var(--color-roast)]/80">
            Live metrics reconciled directly against orders, bills, payments, and occupancy sessions.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <select
            value={preset}
            onChange={(e) => setPreset(e.target.value)}
            className="touch-target rounded-xl border border-[var(--color-border-warm)] bg-white px-3 py-2 text-sm font-semibold"
          >
            <option value="today">Today</option>
            <option value="yesterday">Yesterday</option>
            <option value="7d">Last 7 Days</option>
            <option value="30d">Last 30 Days</option>
          </select>
          <select
            value={tableFilter}
            onChange={(e) => setTableFilter(e.target.value)}
            className="touch-target rounded-xl border border-[var(--color-border-warm)] bg-white px-3 py-2 text-sm"
          >
            <option value="">All Tables</option>
            {Array.from({ length: 10 }, (_, i) => `T-${String(i + 1).padStart(2, "0")}`).map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </div>
      </div>

      {query.isLoading ? (
        <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-8 text-sm">
          Calculating analytics...
        </div>
      ) : query.isError || !data ? (
        <div role="alert" className="flex items-center gap-2 rounded-xl bg-[var(--color-berry)]/10 p-4 text-sm text-[var(--color-berry)]">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>Could not load Owner Analytics. Verify Owner permissions.</span>
        </div>
      ) : (
        <>
          <div className="grid gap-3 grid-cols-2 md:grid-cols-4">
            {[
              { label: "Gross Sales", value: `₹${data.kpis.gross_sales.toFixed(2)}` },
              { label: "Net Sales", value: `₹${data.kpis.net_sales.toFixed(2)}` },
              { label: "Total Orders", value: `${data.kpis.total_orders}` },
              { label: "Avg Order Value", value: `₹${data.kpis.average_order_value.toFixed(2)}` },
              { label: "Paid Amount", value: `₹${data.kpis.paid_amount.toFixed(2)}` },
              { label: "Unpaid Balance", value: `₹${data.kpis.unpaid_amount.toFixed(2)}` },
              { label: "Cash / UPI", value: `₹${data.kpis.cash_total.toFixed(0)} / ₹${data.kpis.upi_total.toFixed(0)}` },
              { label: "Completion Rate", value: `${data.kpis.payment_completion_rate_pct}%` },
            ].map((card) => (
              <div key={card.label} className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-4">
                <p className="text-xs font-medium text-[var(--color-roast)]/70">{card.label}</p>
                <p className="mt-1 text-xl font-black tracking-tight">{card.value}</p>
              </div>
            ))}
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-4">
              <h3 className="font-bold text-sm mb-3">Peak Ordering Hours ({data.range.timezone})</h3>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.peak_hours}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#eee" />
                    <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="orders" fill="#b5652a" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-4 space-y-3">
              <h3 className="font-bold text-sm flex items-center gap-1.5">
                <Clock className="h-4 w-4 text-[var(--color-caramel)]" /> Order Timings (minutes)
              </h3>
              <div className="grid grid-cols-2 gap-3 text-sm">
                <div className="rounded-xl bg-[var(--color-cream)] p-3">
                  <p className="text-xs text-[var(--color-roast)]/75">To First Kitchen Action</p>
                  <p className="font-bold">
                    Avg {data.timings.avg_to_first_action_min ?? "—"} · Med{" "}
                    {data.timings.median_to_first_action_min ?? "—"}
                  </p>
                </div>
                <div className="rounded-xl bg-[var(--color-cream)] p-3">
                  <p className="text-xs text-[var(--color-roast)]/75">To Ready</p>
                  <p className="font-bold">
                    Avg {data.timings.avg_to_ready_min ?? "—"} · Med{" "}
                    {data.timings.median_to_ready_min ?? "—"}
                  </p>
                </div>
                <div className="rounded-xl bg-[var(--color-cream)] p-3">
                  <p className="text-xs text-[var(--color-roast)]/75">To Delivered</p>
                  <p className="font-bold">
                    Avg {data.timings.avg_to_delivered_min ?? "—"} · Med{" "}
                    {data.timings.median_to_delivered_min ?? "—"}
                  </p>
                </div>
                <div className="rounded-xl bg-[var(--color-cream)] p-3">
                  <p className="text-xs text-[var(--color-roast)]/75">Overdue (&gt;15m)</p>
                  <p className="font-bold text-[var(--color-berry)]">{data.kpis.overdue_orders}</p>
                </div>
              </div>
              {data.item_pairs.length > 0 && (
                <div>
                  <p className="text-xs font-semibold mb-1">Frequent Item Pairs</p>
                  <ul className="space-y-1 text-xs">
                    {data.item_pairs.slice(0, 5).map((p) => (
                      <li key={`${p.item_a}|${p.item_b}`} className="flex justify-between">
                        <span>
                          {p.item_a} + {p.item_b}
                        </span>
                        <span className="font-bold">{p.count} orders</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>

          <div className="rounded-2xl border border-[var(--color-border-warm)] bg-white p-4 space-y-2 overflow-x-auto">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-bold text-sm">Table Utilisation (T-01 – T-10)</h3>
              <span className="text-[11px] text-[var(--color-roast)]/75">{data.utilisation_note}</span>
            </div>
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--color-border-warm)] uppercase text-[var(--color-roast)]/75">
                <tr>
                  <th className="py-2 pr-3">Table</th>
                  <th className="py-2 pr-3">Orders</th>
                  <th className="py-2 pr-3">Turns</th>
                  <th className="py-2 pr-3">Occupied (min)</th>
                  <th className="py-2 pr-3">Util %</th>
                  <th className="py-2 text-right">Sales</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--color-border-warm)]">
                {data.table_utilisation.map((t) => (
                  <tr key={t.table_code}>
                    <td className="py-2 pr-3 font-bold">{t.table_code}</td>
                    <td className="py-2 pr-3">{t.orders}</td>
                    <td className="py-2 pr-3">{t.turns}</td>
                    <td className="py-2 pr-3">
                      {t.occupied_minutes}
                      {t.ongoing && (
                        <span className="ml-1 rounded bg-[var(--color-amber-warn)]/15 px-1.5 py-0.5 text-[10px] font-semibold text-[var(--color-amber-warn)]">
                          Ongoing
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-3">
                      {t.utilisation_pct}%
                      {t.is_estimate && (
                        <span className="ml-1 text-[10px] text-[var(--color-roast)]/60">(est.)</span>
                      )}
                    </td>
                    <td className="py-2 text-right font-semibold">₹{t.sales.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
