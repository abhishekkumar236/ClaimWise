"use client"; // error boundaries must be client components

import Link from "next/link";
import { useEffect } from "react";
import { Logo } from "@/components/ui/logo";

// Shown when a page throws while rendering. API failures don't land here: each screen shows those itself.
// `error` may not be an Error (a client component can throw anything), so it is only logged, never shown.
export default function RouteError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <div className="grid min-h-dvh grid-rows-[auto_1fr]">
      <header className="wrap flex h-16 items-center">
        <Logo />
      </header>
      <main id="main" className="wrap grid content-center pb-24">
        <div className="max-w-[34rem]" role="alert">
          <h1 className="text-4xl md:text-5xl">This page stopped working</h1>
          <p className="mt-4 text-lg text-muted">Something went wrong while showing it. Try again, or go back home.</p>
          <div className="mt-8 flex flex-wrap gap-3">
            <button type="button" className="btn btn-primary" onClick={() => retry()}>
              Try again
            </button>
            <Link className="btn btn-ghost" href="/">
              Home page
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
