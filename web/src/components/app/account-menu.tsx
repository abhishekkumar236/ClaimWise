"use client";

import { ChevronDown, LogOut, User as UserIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useLogout } from "@/hooks/use-logout";
import type { User } from "@/lib/api/types";

/** The avatar button and its menu: closes on Escape, on a click outside, or when focus leaves it. */
export function AccountMenu({ user }: { user: User | undefined }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const logout = useLogout();

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    box.current?.querySelector<HTMLElement>("#account-menu a, #account-menu button")?.focus();
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const name = user?.username ?? "";
  return (
    <div
      ref={box}
      className="relative ml-auto"
      onBlur={(event) => {
        if (!box.current?.contains(event.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <button
        ref={button}
        type="button"
        className="btn btn-ghost -mr-2 gap-2 px-2"
        aria-expanded={open}
        aria-controls="account-menu"
        onClick={() => setOpen(!open)}
        disabled={!user}
      >
        <span className="avatar" aria-hidden="true">
          {name.slice(0, 1).toUpperCase() || " "}
        </span>
        <span className="hidden sm:inline">{name}</span>
        <ChevronDown className="icon size-4 text-faint" aria-hidden="true" />
        <span className="sr-only">Account menu</span>
      </button>
      <div id="account-menu" className="menu" hidden={!open}>
        <div className="px-3 pt-2 pb-2.5">
          <p className="text-sm font-medium">{name}</p>
          <p className="truncate text-xs text-faint">{user?.email}</p>
        </div>
        <div className="my-1 h-px bg-line" />
        <Link className="menu-item" href="/account" onClick={() => setOpen(false)}>
          <UserIcon className="icon size-4 text-muted" aria-hidden="true" />
          Account
        </Link>
        <button type="button" className="menu-item w-full" onClick={() => !logout.isPending && logout.mutate()} aria-disabled={logout.isPending}>
          <LogOut className="icon size-4 text-muted" aria-hidden="true" />
          {logout.isPending ? "Logging out" : "Log out"}
        </button>
        {logout.isError ? (
          <p className="px-3 pt-1 pb-2 text-xs text-danger" role="alert">
            You&apos;re still logged in: {logout.error.message}
          </p>
        ) : null}
      </div>
    </div>
  );
}
