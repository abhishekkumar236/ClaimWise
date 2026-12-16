import type { Metadata } from "next";
import Link from "next/link";
import type { CSSProperties } from "react";
import { AuthShell } from "@/components/auth/auth-shell";
import { CarriedQuestion } from "@/components/auth/carried-question";
import { SignupForm } from "@/components/auth/signup-form";

export const metadata: Metadata = {
  title: "Create your account",
  description: "Create a ClaimWise account, upload your policies and ask about them in plain words.",
  alternates: { canonical: "/signup" },
};

export default function SignupPage() {
  return (
    <AuthShell
      switchLine={
        <>
          Have an account?{" "}
          <Link className="link text-ink" href="/login">
            Log in
          </Link>
        </>
      }
      clause="Family Health Plan, clause 4.2"
      quote={
        <>
          Treatment of the following is{" "}
          <mark className="marker-sweep" style={{ "--delay": "500ms" } as CSSProperties}>
            not covered until 24 months
          </mark>{" "}
          of continuous coverage have passed:{" "}
          <mark className="marker-sweep" style={{ "--delay": "950ms" } as CSSProperties}>
            cataract
          </mark>
          ; hernia of all types; joint replacement.
        </>
      }
    >
      <h1 className="text-3xl">Create your account</h1>
      <p className="mt-2 text-muted">Upload your policies and ask about them in plain words.</p>
      <CarriedQuestion when="your account is ready" />
      <SignupForm />
    </AuthShell>
  );
}
