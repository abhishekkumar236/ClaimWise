import { FileText } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { Logo } from "@/components/ui/logo";
import { ThemeSwitch } from "@/components/ui/theme-switch";

// Log in and Create account: the form on the left, and on large screens a sample clause on a dark panel that shows
// what a result looks like (document, version, dates, marked words).

interface AuthShellProps {
  switchLine: ReactNode; // "New here? Create account"
  clause: string; // "Family Health Plan, clause 7.2"
  quote: ReactNode;
  children: ReactNode;
}

export function AuthShell({ switchLine, clause, quote, children }: AuthShellProps) {
  return (
    <div className="auth">
      <main id="main" className="auth-main">
        <div className="auth-top">
          <Logo />
          <p className="text-sm text-muted">{switchLine}</p>
        </div>
        <div className="auth-body">{children}</div>
        <footer className="auth-foot">
          <span>© 2026 ClaimWise</span>
          <Link className="rounded-sm hover:text-ink" href="/legal">
            Privacy
          </Link>
          <Link className="rounded-sm hover:text-ink" href="/legal">
            Terms
          </Link>
          <span className="ml-auto">
            <ThemeSwitch />
          </span>
        </footer>
      </main>

      <aside className="auth-aside scheme-dark" aria-label="An example from a sample policy">
        <p className="flex items-center gap-2 text-sm text-faint">
          <FileText className="icon size-4" aria-hidden="true" />
          {clause}
        </p>
        <figure>
          <blockquote className="auth-quote">{quote}</blockquote>
          <figcaption className="mt-8 flex flex-wrap items-center gap-3 text-sm text-muted">
            <span className="badge badge-neutral">Version 2</span>In force from 1 April 2024
          </figcaption>
        </figure>
        <p className="max-w-[24rem] text-sm text-faint">
          Sample policy. Every result in ClaimWise shows its document, its version and the dates it applies.
        </p>
      </aside>
    </div>
  );
}
