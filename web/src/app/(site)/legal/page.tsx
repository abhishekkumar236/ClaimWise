import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/ui/logo";

// A placeholder until legal review (open point in the prototype README): kept out of search results.
export const metadata: Metadata = {
  title: "Privacy and terms",
  robots: { index: false },
};

export default function LegalPage() {
  return (
    <>
      <header className="border-b border-line">
        <div className="wrap flex h-16 items-center">
          <Logo />
        </div>
      </header>
      <main id="main" className="wrap py-20 md:py-28">
        <div className="max-w-[38rem]">
          <h1 className="text-4xl">Privacy and terms</h1>
          <p className="mt-5 text-lg text-muted">
            The privacy notice and the terms of use are being written and will be published here after legal review,
            before ClaimWise opens to the public.
          </p>
          <p className="mt-4 text-muted">
            Until then: documents you upload are visible only to you, and ClaimWise shows what your documents say. It
            isn&apos;t legal or financial advice.
          </p>
          <div className="mt-10 flex flex-wrap gap-3">
            <Link className="btn btn-primary" href="/">
              Back to the home page
            </Link>
            <Link className="btn btn-secondary" href="/signup">
              Create account
            </Link>
          </div>
        </div>
      </main>
    </>
  );
}
