import type { Metadata } from "next";
import Link from "next/link";
import type { CSSProperties } from "react";
import { AuthShell } from "@/components/auth/auth-shell";
import { CarriedQuestion } from "@/components/auth/carried-question";
import { LoginForm } from "@/components/auth/login-form";

export const metadata: Metadata = {
  title: "Log in",
  description: "Log in to ClaimWise to ask about your insurance policies.",
  alternates: { canonical: "/login" },
};

export default function LoginPage() {
  return (
    <AuthShell
      switchLine={
        <>
          New here?{" "}
          <Link className="link text-ink" href="/signup">
            Create account
          </Link>
        </>
      }
      clause="Family Health Plan, clause 7.2"
      quote={
        <>
          For a planned admission, tell the claims team at least{" "}
          <mark className="marker-sweep" style={{ "--delay": "500ms" } as CSSProperties}>
            48 hours before you are admitted
          </mark>
          . For an emergency, tell them within 24 hours of admission.
        </>
      }
    >
      <h1 className="text-3xl">Log in</h1>
      <p className="mt-2 text-muted">Use the username or email you signed up with.</p>
      <CarriedQuestion when="you've logged in" />
      <LoginForm />
    </AuthShell>
  );
}
