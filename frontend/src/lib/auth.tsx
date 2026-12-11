import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { PageLoader } from "../components/ui";
import { api } from "./api";
import type { User } from "./types";

export interface AuthStatus {
  authenticated: boolean;
  user: User | null;
  needs_setup: boolean;
  registration: "open" | "invite" | "closed";
  smtp: boolean;
}

export function useAuth() {
  const q = useQuery({ queryKey: ["auth"], queryFn: () => api.get<AuthStatus>("/api/auth/status"), staleTime: 5 * 60_000 });
  return { ...q, user: q.data?.user ?? null, status: q.data };
}

export function useLogout() {
  const qc = useQueryClient();
  return async () => {
    try {
      await api.post("/api/auth/logout");
    } finally {
      qc.clear();
      location.assign("/");
    }
  };
}

export function RequireAuth({ children, admin }: { children: ReactNode; admin?: boolean }) {
  const { status, isLoading } = useAuth();
  const loc = useLocation();
  if (isLoading) return <PageLoader />;
  if (!status?.authenticated) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  if (admin && !status.user?.is_admin) return <Navigate to="/app" replace />;
  return <>{children}</>;
}
