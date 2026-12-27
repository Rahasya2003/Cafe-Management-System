import React, { createContext, useContext, useEffect, useState } from "react";
import { apiRequest, getStoredToken, setStoredToken } from "@/shared/api/client";
import type { StaffUser } from "@/shared/types";

interface AuthContextValue {
  user: StaffUser | null;
  loading: boolean;
  loginEmail: (email: string, password: string) => Promise<StaffUser>;
  loginPin: (pin: string) => Promise<StaffUser>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<StaffUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setLoading(false);
      return;
    }
    apiRequest<StaffUser>("/auth/me")
      .then(setUser)
      .catch(() => {
        setStoredToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  async function loginEmail(email: string, password: string): Promise<StaffUser> {
    const res = await apiRequest<{ access_token: string; user: StaffUser }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  }

  async function loginPin(pin: string): Promise<StaffUser> {
    const res = await apiRequest<{ access_token: string; user: StaffUser }>("/auth/pin", {
      method: "POST",
      body: JSON.stringify({ pin }),
    });
    setStoredToken(res.access_token);
    setUser(res.user);
    return res.user;
  }

  async function logout(): Promise<void> {
    try {
      await apiRequest("/auth/logout", { method: "POST" });
    } finally {
      setStoredToken(null);
      setUser(null);
    }
  }

  return (
    <AuthContext.Provider value={{ user, loading, loginEmail, loginPin, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
