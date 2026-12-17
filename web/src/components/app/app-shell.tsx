"use client";

import { CircleAlert, FileText, Search, Users, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { AccountMenu } from "@/components/app/account-menu";
import { LogoMark } from "@/components/ui/logo";
import { ThemeSwitch } from "@/components/ui/theme-switch";
import { useMe } from "@/hooks/use-me";
import { ApiError, apiClient } from "@/lib/api";

interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  adminOnly?: boolean;
}

const NAV: NavItem[] = [
  { href: "/ask", label: "Ask", icon: Search },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/users", label: "Users", icon: Users, adminOnly: true }, // GET /users is for admins only
];

const isCurrent = (pathname: string, href: string) => pathname === href || pathname.startsWith(`${href}/`);

// The frame of every logged-in page (D45): top bar with the main links (a tab bar at the bottom on phones), and the
// session check. proxy.ts already sent visitors without a session cookie to /login; this catches a session that has
// ended (GET /auth/me fails even after a refresh) and sends the user to log in, back to this page afterwards.
export function AppShell({ children }: { children: ReactNode }) {
  const me = useMe();
  const pathname = usePathname();

  useEffect(() => {
    // A full page load, for the reason in hooks/use-logout.ts: nothing of the ended session stays in memory
    const toLogin = () => window.location.replace(`/login?next=${encodeURIComponent(pathname)}`);
    const stopListening = apiClient.onSessionEnded(toLogin);
    if (me.error instanceof ApiError && me.error.status === 401) toLogin();
    return stopListening;
  }, [me.error, pathname]);

  const nav = NAV.filter((item) => !item.adminOnly || me.data?.role === "admin");
  const offline = me.error instanceof ApiError && me.error.status !== 401;

  return (
    <>
      <header className="app-bar">
        <div className="wrap flex h-16 items-center gap-8">
          <Link href="/ask" className="logo">
            <LogoMark />
            ClaimWise
          </Link>
          <nav aria-label="Main" className="hidden items-center gap-7 md:flex">
            {nav.map((item) => (
              <Link
                key={item.href}
                className="app-nav-link"
                href={item.href}
                aria-current={isCurrent(pathname, item.href) ? "page" : undefined}
              >
                {item.label}
              </Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <ThemeSwitch />
            <AccountMenu user={me.data} />
          </div>
        </div>
      </header>

      <main id="main" className="app-main">
        {offline ? (
          <div className="wrap pt-10">
            <div className="alert alert-danger max-w-[44rem]" role="alert">
              <CircleAlert className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
              <div className="flex-1">
                <p className="font-medium">ClaimWise can&apos;t be reached</p>
                <p className="mt-0.5 text-muted">{me.error?.message}</p>
              </div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => me.refetch()}>
                Try again
              </button>
            </div>
          </div>
        ) : (
          children
        )}
      </main>

      <nav className="tabbar" aria-label="Main">
        {nav.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              className="tabbar-link"
              href={item.href}
              aria-current={isCurrent(pathname, item.href) ? "page" : undefined}
            >
              <Icon className="icon size-5" aria-hidden="true" />
              {item.label}
            </Link>
          );
        })}
      </nav>
    </>
  );
}
