import Link from "next/link";
import { SessionSwitch } from "@/components/site/session-switch";
import { Logo } from "@/components/ui/logo";
import { ThemeSwitch } from "@/components/ui/theme-switch";

export function SiteFooter() {
  return (
    <footer className="border-t border-line">
      <div className="wrap grid gap-10 py-14 md:grid-cols-[minmax(0,2fr)_repeat(3,minmax(0,1fr))]">
        <div>
          <Logo />
          <p className="mt-3 max-w-[18rem] text-sm text-muted">The clauses in your insurance documents, found and marked.</p>
        </div>
        <nav aria-label="Product" className="footer-col">
          <p>Product</p>
          <a href="#how">How it works</a>
          <a href="#questions">Question types</a>
          <a href="#versions">Versions</a>
          <a href="#faq">FAQ</a>
        </nav>
        <nav aria-label="Account" className="footer-col">
          <p>Account</p>
          <SessionSwitch
            loggedIn={
              <>
                <Link href="/ask">Open ClaimWise</Link>
                <Link href="/account">Account settings</Link>
              </>
            }
            loggedOut={
              <>
                <Link href="/login">Log in</Link>
                <Link href="/signup">Create account</Link>
              </>
            }
          />
        </nav>
        <nav aria-label="Legal" className="footer-col">
          <p>Legal</p>
          <Link href="/legal">Privacy</Link>
          <Link href="/legal">Terms</Link>
        </nav>
      </div>
      <div className="wrap flex flex-wrap items-center justify-between gap-3 border-t border-line py-6 text-xs text-faint">
        <p>© 2026 ClaimWise</p>
        <p>ClaimWise shows what your documents say. It isn&apos;t legal or financial advice.</p>
        <ThemeSwitch />
      </div>
    </footer>
  );
}
