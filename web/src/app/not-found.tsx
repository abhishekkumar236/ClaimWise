import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/ui/logo";

export const metadata: Metadata = { title: "Page not found", robots: { index: false } };

export default function NotFound() {
  return (
    <div className="grid min-h-dvh grid-rows-[auto_1fr]">
      <header className="wrap flex h-16 items-center">
        <Logo />
      </header>
      <main id="main" className="wrap grid content-center pb-24">
        <div className="max-w-[34rem]">
          <p className="fine-print">
            Clause 404. The page at this address <mark>does not exist</mark>, or it has moved.
          </p>
          <h1 className="mt-4 text-4xl md:text-5xl">Page not found</h1>
          <p className="mt-4 text-lg text-muted">Check the address, or go back to somewhere you know.</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link className="btn btn-primary" href="/ask">
              Go to Ask
            </Link>
            <Link className="btn btn-secondary" href="/documents">
              Your documents
            </Link>
            <Link className="btn btn-ghost" href="/">
              Home page
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
