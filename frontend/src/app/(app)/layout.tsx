import type { ReactNode } from "react";

import { AppShell } from "@/components/app-shell";

// Session cookies are scoped to /api, so pages are gated client-side; every request the
// pages make is authorized by the API itself.
export default function AppLayout({ children }: { children: ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
