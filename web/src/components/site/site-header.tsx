"use client";

import { Menu, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { SessionSwitch } from "@/components/site/session-switch";
import { Logo } from "@/components/ui/logo";

const SECTIONS = [
  { href: "#how", label: "How it works" },
  { href: "#questions", label: "Question types" },
  { href: "#versions", label: "Versions" },
  { href: "#faq", label: "FAQ" },
];

/** The marketing page's header: a line under it once the page scrolls, and a menu on phones. A logged-in visitor
 *  gets "Open ClaimWise" instead of Log in / Create account (D51). */
export function SiteHeader() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    // No call now: a page opened part-way down gets a scroll event when the browser restores the position
    const onScroll = () => setScrolled(window.scrollY > 8);
    addEventListener("scroll", onScroll, { passive: true });
    return () => removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      document.getElementById("menu-button")?.focus();
    };
    // SmoothScroll tells us when a section link was followed, so the menu closes behind it
    const onJump = () => setOpen(false);
    addEventListener("keydown", onKey);
    addEventListener("claimwise:jump", onJump);
    return () => {
      removeEventListener("keydown", onKey);
      removeEventListener("claimwise:jump", onJump);
    };
  }, [open]);

  const Icon = open ? X : Menu;
  return (
    <header id="top" className="site-header sticky top-0 z-40 bg-paper" data-scrolled={scrolled ? "" : undefined}>
      <div className="wrap flex h-16 items-center gap-8">
        <Logo />
        <nav aria-label="Main" className="hidden items-center gap-7 md:flex">
          {SECTIONS.map((section) => (
            <a key={section.href} className="nav-link" href={section.href}>
              {section.label}
            </a>
          ))}
        </nav>
        <div className="ml-auto hidden items-center gap-2 md:flex">
          <SessionSwitch
            loggedIn={
              <Link className="btn btn-primary btn-sm" href="/ask">
                Open ClaimWise
              </Link>
            }
            loggedOut={
              <>
                <Link className="btn btn-ghost btn-sm" href="/login">
                  Log in
                </Link>
                <Link className="btn btn-primary btn-sm" href="/signup">
                  Create account
                </Link>
              </>
            }
          />
        </div>
        <button
          id="menu-button"
          type="button"
          className="btn btn-ghost btn-icon -mr-2.5 ml-auto md:hidden"
          aria-expanded={open}
          aria-controls="menu"
          aria-label={open ? "Close menu" : "Open menu"}
          onClick={() => setOpen(!open)}
        >
          <Icon className="icon size-5" aria-hidden="true" />
        </button>
      </div>
      <div id="menu" className="border-t border-line md:hidden" hidden={!open}>
        <nav aria-label="Main" className="wrap grid py-3">
          {SECTIONS.map((section) => (
            <a key={section.href} className="flex min-h-11 items-center text-base" href={section.href}>
              {section.label}
            </a>
          ))}
          <SessionSwitch
            loggedIn={
              <div className="mt-3 grid pb-2">
                <Link className="btn btn-primary" href="/ask">
                  Open ClaimWise
                </Link>
              </div>
            }
            loggedOut={
              <div className="mt-3 grid grid-cols-2 gap-2 pb-2">
                <Link className="btn btn-secondary" href="/login">
                  Log in
                </Link>
                <Link className="btn btn-primary" href="/signup">
                  Create account
                </Link>
              </div>
            }
          />
        </nav>
      </div>
    </header>
  );
}
