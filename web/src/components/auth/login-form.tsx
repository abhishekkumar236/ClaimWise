"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { FormAlert, SubmitButton, type FormAlertText } from "@/components/auth/form-alert";
import { PasswordField, TextField } from "@/components/ui/field";
import { api, ApiError } from "@/lib/api";
import { keys } from "@/lib/query-keys";
import { rules, safeNext } from "@/lib/validation";

type Field = "login" | "password";

export function LoginForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Record<Field, string>>({ login: "", password: "" });
  const [errors, setErrors] = useState<Partial<Record<Field, string | null>>>({});
  const [alert, setAlert] = useState<FormAlertText | null>(null);

  const login = useMutation({
    mutationFn: () => api.auth.login({ login: values.login.trim(), password: values.password }),
    onSuccess: (user) => {
      queryClient.setQueryData(keys.me, user);
      // ?next= is where the user was going before being sent here; only a path on this site is followed
      router.replace(safeNext(new URLSearchParams(window.location.search).get("next")));
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "invalid_credentials") {
        setAlert({ title: error.message, text: "Check both and try again. Passwords are case-sensitive." });
      } else {
        setAlert({ title: "You couldn't be logged in", text: error.message });
      }
    },
  });

  const change = (field: Field, value: string) => {
    setValues({ ...values, [field]: value });
    setErrors({ ...errors, [field]: null });
  };

  const busy = login.isPending || login.isSuccess; // stays busy while the next page opens

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy) return; // already sent: the button is aria-disabled, not disabled
    setAlert(null);
    const found = { login: rules.login(values.login), password: rules.loginPassword(values.password) };
    setErrors(found);
    const firstInvalid = (Object.keys(found) as Field[]).find((field) => found[field]);
    if (firstInvalid) {
      document.getElementById(firstInvalid)?.focus();
      return;
    }
    login.mutate();
  };

  return (
    <>
      <FormAlert alert={alert} />
      <form className="mt-8 grid gap-5" onSubmit={submit} noValidate>
        <TextField
          id="login"
          name="login"
          label="Username or email"
          type="text"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={120}
          required
          value={values.login}
          onChange={(event) => change("login", event.target.value)}
          error={errors.login}
        />
        <PasswordField
          id="password"
          name="password"
          label="Password"
          autoComplete="current-password"
          maxLength={128}
          required
          value={values.password}
          onChange={(event) => change("password", event.target.value)}
          error={errors.password}
        />
        <SubmitButton busy={busy} label="Log in" busyLabel="Logging in" />
      </form>
    </>
  );
}
