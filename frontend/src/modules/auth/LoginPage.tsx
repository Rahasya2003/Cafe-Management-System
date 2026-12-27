import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Coffee, KeyRound, Mail, AlertCircle } from "lucide-react";
import { useAuth } from "./AuthContext";
import type { StaffRole } from "@/shared/types";

function homeForRole(role: StaffRole): string {
  if (role === "OWNER") return "/owner";
  if (role === "MANAGER") return "/manager";
  return "/kitchen";
}

export function LoginPage() {
  const { loginEmail, loginPin } = useAuth();
  const navigate = useNavigate();
  const [tab, setTab] = useState<"email" | "pin">("email");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = tab === "email" ? await loginEmail(email, password) : await loginPin(pin);
      navigate(homeForRole(user.role), { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="min-h-screen flex flex-col items-center justify-center px-4 py-10">
      <div className="flex items-center gap-2.5 mb-6">
        <span className="inline-flex h-11 w-11 items-center justify-center rounded-xl bg-[var(--color-espresso)] text-[var(--color-cream)]">
          <Coffee className="h-6 w-6" aria-hidden="true" />
        </span>
        <span className="text-xl font-bold">Roasted Bean Cafe</span>
      </div>

      <div className="w-full max-w-md rounded-2xl border border-[var(--color-border-warm)] bg-[var(--color-foam)] p-6 shadow-sm">
        <div role="tablist" className="grid grid-cols-2 gap-2 rounded-xl bg-[var(--color-latte)] p-1 mb-5">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "email"}
            onClick={() => {
              setTab("email");
              setError(null);
            }}
            className={`touch-target flex items-center justify-center gap-2 rounded-lg text-sm font-semibold ${
              tab === "email" ? "bg-white shadow-xs" : "text-[var(--color-roast)]/80"
            }`}
          >
            <Mail className="h-4 w-4" aria-hidden="true" />
            Owner / Manager
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "pin"}
            onClick={() => {
              setTab("pin");
              setError(null);
            }}
            className={`touch-target flex items-center justify-center gap-2 rounded-lg text-sm font-semibold ${
              tab === "pin" ? "bg-white shadow-xs" : "text-[var(--color-roast)]/80"
            }`}
          >
            <KeyRound className="h-4 w-4" aria-hidden="true" />
            Kitchen PIN
          </button>
        </div>

        {error && (
          <div role="alert" className="mb-4 flex items-center gap-2 rounded-xl bg-[var(--color-berry)]/10 px-3 py-2.5 text-sm text-[var(--color-berry)]">
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {tab === "email" ? (
            <>
              <div>
                <label htmlFor="email" className="block text-sm font-medium mb-1">Email</label>
                <input
                  id="email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3.5 py-2.5"
                />
              </div>
              <div>
                <label htmlFor="password" className="block text-sm font-medium mb-1">Password</label>
                <input
                  id="password"
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3.5 py-2.5"
                />
              </div>
            </>
          ) : (
            <div>
              <label htmlFor="pin" className="block text-sm font-medium mb-1">Kitchen PIN</label>
              <input
                id="pin"
                type="password"
                inputMode="numeric"
                pattern="\d{4,8}"
                maxLength={8}
                required
                value={pin}
                onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
                placeholder="••••"
                className="touch-target w-full rounded-xl border border-[var(--color-border-warm)] px-3.5 py-2.5 text-center text-xl tracking-[0.4em] font-bold"
              />
            </div>
          )}
          <button
            type="submit"
            disabled={submitting}
            className="touch-target w-full rounded-xl bg-[var(--color-espresso)] py-3 font-semibold text-[var(--color-cream)] hover:bg-[var(--color-roast)] disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>
      </div>
    </main>
  );
}
