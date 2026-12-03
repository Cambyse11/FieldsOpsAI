"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, type ReactNode } from "react";

import { api, ApiError } from "@/lib/api/client";
import { sessionSchema, type Session } from "@/lib/api/schemas";

/**
 * The signed-in user and their permissions, from `GET /auth/me`. The UI uses permissions
 * only to hide actions the server would refuse; every check is enforced by the API.
 */
export type Permission =
  | "equipment:read"
  | "incidents:read"
  | "incidents:create"
  | "incidents:update"
  | "documents:read"
  | "documents:upload"
  | "documents:manage"
  | "interventions:read"
  | "interventions:propose"
  | "interventions:approve"
  | "agent:run"
  | "mcp:use"
  | "analytics:read"
  | "observability:read"
  | "audit:read"
  | "users:manage"
  | "evaluations:run";

type SessionContext = Session & { can: (permission: Permission) => boolean };

const Context = createContext<SessionContext | null>(null);

export function useSessionQuery() {
  return useQuery({
    queryKey: ["session"],
    queryFn: () => api("/auth/me", sessionSchema),
    retry: (count, error) => !(error instanceof ApiError && error.status === 401) && count < 2,
    staleTime: 60_000,
  });
}

export function SessionProvider({ session, children }: { session: Session; children: ReactNode }) {
  const can = (permission: Permission) => session.permissions.includes(permission);
  return <Context.Provider value={{ ...session, can }}>{children}</Context.Provider>;
}

export function useSession(): SessionContext {
  const value = useContext(Context);
  if (!value) throw new Error("useSession must be used inside SessionProvider");
  return value;
}

export function useResetSession() {
  const client = useQueryClient();
  return () => client.clear();
}
