import { Suspense, lazy, useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { Coffee, LogOut, LayoutGrid, UtensilsCrossed, ClipboardList, BarChart3, Download } from "lucide-react";
import { AuthProvider, useAuth } from "@/modules/auth/AuthContext";
import { LoginPage } from "@/modules/auth/LoginPage";
import { CustomerMenuEntry } from "@/modules/customer-menu/CustomerMenuEntry";
import { MenuManagementPanel } from "@/modules/menu-management/MenuManagementPanel";
import { TablesQrPanel } from "@/modules/tables-qr/TablesQrPanel";
import { KitchenDisplayPanel } from "@/modules/kitchen-display/KitchenDisplayPanel";
import { ManagerOrdersPanel } from "@/modules/order-management/ManagerOrdersPanel";
import { DataExportsPanel } from "@/modules/data-exports/DataExportsPanel";
import type { StaffRole } from "@/shared/types";

const OwnerAnalyticsPanel = lazy(() =>
  import("@/modules/owner-analytics/OwnerAnalyticsPanel").then((m) => ({
    default: m.OwnerAnalyticsPanel,
  }))
);

function OperationsWorkspace({ allowed, title }: { allowed: StaffRole[]; title: string }) {
  const { user, loading, logout } = useAuth();
  const [tab, setTab] = useState<"orders" | "tables" | "menu" | "analytics" | "exports">("orders");

  if (loading) return <div className="p-8 text-sm">Loading session...</div>;
  if (!user) return <Navigate to="/login" replace />;
  if (!allowed.includes(user.role)) {
    return (
      <main className="min-h-screen flex items-center justify-center p-6">
        <div className="max-w-md rounded-2xl border border-[var(--color-border-warm)] bg-white p-6 text-center">
          <h1 className="text-xl font-bold">Access Restricted</h1>
          <p className="mt-1 text-sm text-[var(--color-roast)]/80">
            Your role ({user.role}) cannot access this workspace.
          </p>
        </div>
      </main>
    );
  }

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--color-border-warm)] bg-white px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Coffee className="h-5 w-5 text-[var(--color-caramel)]" aria-hidden="true" />
          <div>
            <h1 className="font-bold leading-tight">{title}</h1>
            <p className="text-xs text-[var(--color-roast)]/75">
              {user.name} · {user.role}
            </p>
          </div>
        </div>

        <nav className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setTab("orders")}
            className={`touch-target inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold ${
              tab === "orders"
                ? "bg-[var(--color-espresso)] text-[var(--color-cream)]"
                : "border border-[var(--color-border-warm)] hover:bg-[var(--color-latte)]"
            }`}
          >
            <ClipboardList className="h-4 w-4" aria-hidden="true" />
            Live Orders
          </button>
          <button
            type="button"
            onClick={() => setTab("tables")}
            className={`touch-target inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold ${
              tab === "tables"
                ? "bg-[var(--color-espresso)] text-[var(--color-cream)]"
                : "border border-[var(--color-border-warm)] hover:bg-[var(--color-latte)]"
            }`}
          >
            <LayoutGrid className="h-4 w-4" aria-hidden="true" />
            Tables &amp; QR
          </button>
          <button
            type="button"
            onClick={() => setTab("menu")}
            className={`touch-target inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold ${
              tab === "menu"
                ? "bg-[var(--color-espresso)] text-[var(--color-cream)]"
                : "border border-[var(--color-border-warm)] hover:bg-[var(--color-latte)]"
            }`}
          >
            <UtensilsCrossed className="h-4 w-4" aria-hidden="true" />
            Menu
          </button>
          {user.role === "OWNER" && (
            <>
              <button
                type="button"
                onClick={() => setTab("analytics")}
                className={`touch-target inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold ${
                  tab === "analytics"
                    ? "bg-[var(--color-espresso)] text-[var(--color-cream)]"
                    : "border border-[var(--color-border-warm)] hover:bg-[var(--color-latte)]"
                }`}
              >
                <BarChart3 className="h-4 w-4" aria-hidden="true" />
                Owner Analytics
              </button>
              <button
                type="button"
                onClick={() => setTab("exports")}
                className={`touch-target inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold ${
                  tab === "exports"
                    ? "bg-[var(--color-espresso)] text-[var(--color-cream)]"
                    : "border border-[var(--color-border-warm)] hover:bg-[var(--color-latte)]"
                }`}
              >
                <Download className="h-4 w-4" aria-hidden="true" />
                Data Export
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => void logout()}
            className="touch-target inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-warm)] px-3 py-2 text-sm font-semibold hover:bg-[var(--color-latte)]"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            Sign Out
          </button>
        </nav>
      </header>

      <main className="flex-1 mx-auto w-full max-w-6xl p-4 sm:p-6">
        {tab === "orders" ? (
          <ManagerOrdersPanel />
        ) : tab === "tables" ? (
          <TablesQrPanel isOwner={user.role === "OWNER"} />
        ) : tab === "menu" ? (
          <MenuManagementPanel />
        ) : tab === "analytics" && user.role === "OWNER" ? (
          <Suspense fallback={<div className="p-6 text-sm">Loading Owner Analytics...</div>}>
            <OwnerAnalyticsPanel />
          </Suspense>
        ) : tab === "exports" && user.role === "OWNER" ? (
          <DataExportsPanel />
        ) : (
          <ManagerOrdersPanel />
        )}
      </main>
    </div>
  );
}

function KitchenShell() {
  const { user, loading, logout } = useAuth();
  if (loading) return <div className="p-8 text-sm">Loading session...</div>;
  if (!user) return <Navigate to="/login" replace />;
  if (user.role !== "KITCHEN" && user.role !== "OWNER") {
    return <Navigate to="/manager" replace />;
  }
  return (
    <div className="min-h-screen flex flex-col">
      <header className="flex items-center justify-between border-b border-[var(--color-border-warm)] bg-[var(--color-espresso)] px-4 py-3 text-[var(--color-cream)]">
        <div className="flex items-center gap-2.5">
          <Coffee className="h-5 w-5 text-[var(--color-caramel)]" aria-hidden="true" />
          <div>
            <h1 className="font-bold leading-tight">Kitchen Display</h1>
            <p className="text-xs text-[var(--color-cream)]/75">
              {user.name} · {user.role}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void logout()}
          className="touch-target inline-flex items-center gap-1.5 rounded-xl border border-white/25 px-3 py-2 text-sm font-semibold"
        >
          <LogOut className="h-4 w-4" aria-hidden="true" />
          Sign Out
        </button>
      </header>
      <main className="flex-1 p-4 sm:p-6">
        <KitchenDisplayPanel />
      </main>
    </div>
  );
}

function Landing() {
  return (
    <main className="min-h-screen flex flex-col items-center justify-center p-6 text-center">
      <div className="inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-[var(--color-espresso)] text-[var(--color-cream)] mb-4">
        <Coffee className="h-7 w-7" aria-hidden="true" />
      </div>
      <h1 className="text-3xl font-bold">Roasted Bean Cafe</h1>
      <p className="mt-2 max-w-md text-sm text-[var(--color-roast)]/80">
        Scan your table QR code (/menu/token) to browse the menu with zero login, or sign in to the staff portal.
      </p>
      <Link
        to="/login"
        className="mt-6 touch-target inline-flex items-center rounded-xl bg-[var(--color-espresso)] px-6 py-3 font-semibold text-[var(--color-cream)] hover:bg-[var(--color-roast)]"
      >
        Staff Sign In
      </Link>
    </main>
  );
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/menu/:token" element={<CustomerMenuEntry />} />
          <Route path="/kitchen" element={<KitchenShell />} />
          <Route
            path="/manager"
            element={<OperationsWorkspace allowed={["MANAGER", "OWNER"]} title="Manager Operations" />}
          />
          <Route
            path="/owner"
            element={<OperationsWorkspace allowed={["OWNER"]} title="Owner Workspace" />}
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
