"use client";

import {
  Activity,
  BookOpen,
  Bot,
  Cpu,
  Gauge,
  KeyRound,
  LogOut,
  ShieldCheck,
  Siren,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { apiVoid, ApiError } from "@/lib/api/client";
import {
  SessionProvider,
  useResetSession,
  useSession,
  useSessionQuery,
  type Permission,
} from "@/lib/session";
import { cn } from "@/lib/utils";

type NavItem = { href: string; label: string; icon: LucideIcon; permission: Permission };

export const NAV: NavItem[] = [
  { href: "/", label: "Dashboard", icon: Gauge, permission: "incidents:read" },
  { href: "/assistant", label: "Assistant", icon: Bot, permission: "agent:run" },
  { href: "/incidents", label: "Incidents", icon: Siren, permission: "incidents:read" },
  { href: "/equipment", label: "Equipment", icon: Cpu, permission: "equipment:read" },
  { href: "/knowledge", label: "Knowledge base", icon: BookOpen, permission: "documents:read" },
  { href: "/approvals", label: "Approvals", icon: ShieldCheck, permission: "interventions:read" },
  {
    href: "/observability",
    label: "Observability",
    icon: Activity,
    permission: "observability:read",
  },
];

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function Sidebar() {
  const pathname = usePathname();
  const { can } = useSession();
  return (
    <aside className="bg-sidebar text-sidebar-foreground flex w-60 shrink-0 flex-col">
      <div className="flex h-14 items-center gap-2 px-5 font-semibold">
        <Activity className="size-5" aria-hidden />
        FieldOps AI
      </div>
      <nav aria-label="Main" className="flex-1 space-y-1 px-3 py-2">
        {NAV.filter((item) => can(item.permission)).map((item) => (
          <Link
            key={item.href}
            href={item.href}
            aria-current={isActive(pathname, item.href) ? "page" : undefined}
            className={cn(
              "hover:bg-sidebar-accent flex items-center gap-3 rounded-md px-3 py-2 text-sm",
              isActive(pathname, item.href) && "bg-sidebar-accent font-medium",
            )}
          >
            <item.icon className="size-4" aria-hidden />
            {item.label}
          </Link>
        ))}
      </nav>
      <p className="px-5 pb-4 text-xs opacity-70">Field actions are simulated in this demo.</p>
    </aside>
  );
}

function UserMenu() {
  const { user, can } = useSession();
  const router = useRouter();
  const reset = useResetSession();

  async function logout() {
    await apiVoid("/auth/logout", { method: "POST" }).catch(() => undefined);
    reset();
    router.replace("/login");
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="sm" aria-label="Account menu">
          {user.full_name}
          <span className="text-muted-foreground">· {user.role.toLowerCase()}</span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel className="font-normal">
          <div className="text-sm">{user.full_name}</div>
          <div className="text-muted-foreground text-xs">{user.email}</div>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {can("mcp:use") && (
          <DropdownMenuItem asChild>
            <Link href="/settings/tokens">
              <KeyRound aria-hidden /> API tokens
            </Link>
          </DropdownMenuItem>
        )}
        <DropdownMenuItem onSelect={logout}>
          <LogOut aria-hidden /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const session = useSessionQuery();
  const router = useRouter();
  const pathname = usePathname();
  const unauthenticated = session.error instanceof ApiError && session.error.status === 401;

  useEffect(() => {
    if (unauthenticated) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [unauthenticated, router, pathname]);

  if (!session.data) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        {session.error && !unauthenticated ? (
          <p role="alert" className="text-destructive text-sm">
            The API is unreachable. Try again shortly.
          </p>
        ) : (
          <Skeleton className="h-8 w-48" />
        )}
      </div>
    );
  }

  return (
    <SessionProvider session={session.data}>
      <div className="flex min-h-screen">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="bg-card flex h-14 items-center justify-end border-b px-6">
            <UserMenu />
          </header>
          <main className="flex-1 p-6">{children}</main>
        </div>
      </div>
    </SessionProvider>
  );
}
