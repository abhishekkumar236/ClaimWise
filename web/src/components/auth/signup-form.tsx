"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { FormAlert, SubmitButton, type FormAlertText } from "@/components/auth/form-alert";
import { PasswordField, TextField } from "@/components/ui/field";
import { api, ApiError } from "@/lib/api";
import { keys } from "@/lib/query-keys";
import { rules, safeNext, TAKEN } from "@/lib/validation";

type Field = "username" | "email" | "password";

export function SignupForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Record<Field, string>>({ username: "", email: "", password: "" });
  const [errors, setErrors] = useState<Partial<Record<Field, string | null>>>({});
  const [alert, setAlert] = useState<FormAlertText | null>(null);

  const signup = useMutation({
    mutationFn: () =>
      api.auth.signup({ username: values.username, email: values.email.trim(), password: values.password }),
    onSuccess: (user) => {
      queryClient.setQueryData(keys.me, user);
      router.replace(safeNext(new URLSearchParams(window.location.search).get("next")));
    },
    onError: (error) => {
      // A taken name belongs under its field; anything else is about the whole form
      if (error instanceof ApiError && (error.code === "username_taken" || error.code === "email_taken")) {
        const field: Field = error.code === "username_taken" ? "username" : "email";
        setErrors({ [field]: TAKEN[error.code] });
        document.getElementById(field)?.focus();
        return;
      }
      setAlert({ title: "Your account couldn't be created", text: error.message });
    },
  });

  const change = (field: Field, value: string) => {
    setValues({ ...values, [field]: value });
    setErrors({ ...errors, [field]: null });
  };

  const busy = signup.isPending || signup.isSuccess;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy) return; // already sent: the button is aria-disabled, not disabled
    setAlert(null);
    const found = {
      username: rules.username(values.username),
      email: rules.email(values.email),
      password: rules.newPassword(values.password),
    };
    setErrors(found);
    const firstInvalid = (Object.keys(found) as Field[]).find((field) => found[field]);
    if (firstInvalid) {
      document.getElementById(firstInvalid)?.focus();
      return;
    }
    signup.mutate();
  };

  return (
    <>
      <FormAlert alert={alert} />
      <form className="mt-8 grid gap-5" onSubmit={submit} noValidate>
        <TextField
          id="username"
          name="username"
          label="Username"
          type="text"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={50}
          required
          hint="3 to 50 characters: letters, numbers, dots, dashes or underscores."
          value={values.username}
          onChange={(event) => change("username", event.target.value)}
          error={errors.username}
        />
        <TextField
          id="email"
          name="email"
          label="Email"
          type="email"
          autoComplete="email"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={120}
          required
          value={values.email}
          onChange={(event) => change("email", event.target.value)}
          error={errors.email}
        />
        <PasswordField
          id="password"
          name="password"
          label="Password"
          autoComplete="new-password"
          maxLength={128}
          required
          hint="At least 8 characters."
          value={values.password}
          onChange={(event) => change("password", event.target.value)}
          error={errors.password}
        />
        <SubmitButton busy={busy} label="Create account" busyLabel="Creating account" />
        <p className="text-xs text-faint">
          By creating an account, you agree to the{" "}
          <Link className="link text-muted" href="/legal">
            Terms
          </Link>{" "}
          and the{" "}
          <Link className="link text-muted" href="/legal">
            Privacy notice
          </Link>
          .
        </p>
      </form>
    </>
  );
}
