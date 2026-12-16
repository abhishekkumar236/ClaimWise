import Link from "next/link";

/** The mark: a page with one line marked by the highlighter. */
export function LogoMark() {
  return (
    <svg className="size-6" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="4" y="2.75" width="16" height="18.5" rx="2.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <rect x="6.5" y="9.6" width="11" height="3.4" rx="1" fill="var(--color-marker)" />
      <path d="M7.75 6.4h8.5M7.75 16.4h5.5" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function Logo({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="logo">
      <LogoMark />
      ClaimWise
    </Link>
  );
}
