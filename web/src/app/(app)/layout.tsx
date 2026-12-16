import type { Metadata } from "next";
import { AppShell } from "@/components/app/app-shell";

// Logged-in pages: never in search results, and drawn in the browser from the API's data (D44).
export const metadata: Metadata = { robots: { index: false, follow: false } };

export default function AppLayout({ children }: LayoutProps<"/">) {
  return <AppShell>{children}</AppShell>;
}
