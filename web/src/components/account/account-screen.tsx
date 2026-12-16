"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LogOut, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/ui/dialog";
import { TextField } from "@/components/ui/field";
import { Toast } from "@/components/ui/toast";
import { DOCUMENTS_PAGE_SIZE, useDocumentsPage } from "@/hooks/use-documents";
import { useLogout } from "@/hooks/use-logout";
import { useMe } from "@/hooks/use-me";
import { api, ApiError } from "@/lib/api";
import type { ProfileInput, User } from "@/lib/api/types";
import { formatDate, plural } from "@/lib/format";
import { keys } from "@/lib/query-keys";
import { rules, TAKEN } from "@/lib/validation";

export function AccountScreen() {
  const me = useMe();
  const [toast, setToast] = useState<string | null>(null);
  return (
    <div className="wrap pt-10 md:pt-14">
      <div className="mx-auto max-w-[44rem]">
        <h1 className="text-3xl md:text-4xl">Account</h1>
        {me.data ? (
          <AccountSections user={me.data} onSaved={() => setToast("Changes saved")} />
        ) : (
          <span className="skeleton mt-10 block h-40" />
        )}
      </div>
      <Toast message={toast} onDone={() => setToast(null)} />
    </div>
  );
}

type Field = "username" | "email";

function AccountSections({ user, onSaved }: { user: User; onSaved: () => void }) {
  const queryClient = useQueryClient();
  const logout = useLogout();
  const [values, setValues] = useState<Record<Field, string>>({ username: user.username, email: user.email });
  const [errors, setErrors] = useState<Partial<Record<Field, string | null>>>({});
  const [deleting, setDeleting] = useState(false);

  // Only what changed is sent: {"email": "new@x.com"} keeps the username
  const changes: ProfileInput = {};
  if (values.username !== user.username) changes.username = values.username;
  if (values.email.trim().toLowerCase() !== user.email) changes.email = values.email.trim();
  const changed = Object.keys(changes).length > 0;

  const save = useMutation({
    mutationFn: () => api.users.update(user.id, changes),
    onSuccess: (saved) => {
      queryClient.setQueryData(keys.me, saved);
      // The form takes the saved values. Not a remount (key): that would drop keyboard focus from the Save button.
      setValues({ username: saved.username, email: saved.email });
      onSaved();
    },
    onError: (error) => {
      if (error instanceof ApiError && (error.code === "username_taken" || error.code === "email_taken")) {
        const field: Field = error.code === "username_taken" ? "username" : "email";
        setErrors({ [field]: TAKEN[error.code] });
        document.getElementById(field)?.focus();
        return;
      }
      setErrors({ username: error.message });
    },
  });

  const change = (field: Field, value: string) => {
    setValues({ ...values, [field]: value });
    setErrors({ ...errors, [field]: null });
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!changed || save.isPending) return;
    const found = {
      username: changes.username === undefined ? null : rules.username(values.username),
      email: changes.email === undefined ? null : rules.email(values.email),
    };
    setErrors(found);
    const firstInvalid = (Object.keys(found) as Field[]).find((field) => found[field]);
    if (firstInvalid) return document.getElementById(firstInvalid)?.focus();
    save.mutate();
  };

  return (
    <>
      <section className="mt-10 grid gap-6 border-t border-line pt-8 md:grid-cols-[12rem_minmax(0,1fr)]" aria-labelledby="profile-heading">
        <div>
          <h2 id="profile-heading" className="text-lg">
            Profile
          </h2>
          <p className="mt-1 text-sm text-muted">You log in with either one.</p>
        </div>
        <form className="grid gap-5" onSubmit={submit} noValidate>
          <TextField
            id="username"
            name="username"
            label="Username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={50}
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
            value={values.email}
            onChange={(event) => change("email", event.target.value)}
            error={errors.email}
          />
          <div className="flex items-center gap-3">
            <button type="submit" className="btn btn-primary" aria-disabled={!changed || save.isPending} aria-busy={save.isPending}>
              {save.isPending ? <span className="spinner" aria-hidden="true" /> : null}
              {save.isPending ? "Saving" : "Save changes"}
            </button>
          </div>
        </form>
      </section>

      <section className="mt-10 grid gap-6 border-t border-line pt-8 md:grid-cols-[12rem_minmax(0,1fr)]" aria-labelledby="security-heading">
        <div>
          <h2 id="security-heading" className="text-lg">
            Password and access
          </h2>
        </div>
        <div className="grid gap-5">
          <dl className="facts">
            <dt>Role</dt>
            <dd className="flex flex-wrap items-center gap-2">
              {user.role === "admin" ? (
                <>
                  <span className="badge badge-neutral">Admin</span>
                  <span className="text-muted">Can add documents to the shared library</span>
                </>
              ) : (
                <span className="text-muted">User</span>
              )}
            </dd>
            <dt>Member since</dt>
            <dd>{formatDate(user.created_at)}</dd>
            <dt>Password</dt>
            <dd className="text-muted">Changing your password isn&apos;t available yet.</dd>
          </dl>
          <div>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => !logout.isPending && logout.mutate()}
              aria-disabled={logout.isPending}
            >
              <LogOut className="icon size-4.5" aria-hidden="true" />
              {logout.isPending ? "Logging out" : "Log out on this device"}
            </button>
            {logout.isError ? (
              <p className="mt-2 text-sm text-danger" role="alert">
                You&apos;re still logged in: {logout.error.message}
              </p>
            ) : null}
          </div>
        </div>
      </section>

      <section className="mt-10 grid gap-6 border-t border-line pt-8 md:grid-cols-[12rem_minmax(0,1fr)]" aria-labelledby="delete-heading">
        <div>
          <h2 id="delete-heading" className="text-lg">
            Delete account
          </h2>
        </div>
        <div className="grid justify-items-start gap-4">
          <p className="text-muted">
            Deletes your account and your private documents for good. Shared library documents you added stay.
          </p>
          <button type="button" className="btn btn-danger" onClick={() => setDeleting(true)}>
            <Trash2 className="icon size-4.5" aria-hidden="true" />
            Delete account
          </button>
        </div>
      </section>

      <DeleteAccountDialog user={user} open={deleting} onClose={() => setDeleting(false)} />
    </>
  );
}

/** Deleting needs the username typed in: a slip of the mouse can't delete an account. */
function DeleteAccountDialog({ user, open, onClose }: { user: User; open: boolean; onClose: () => void }) {
  const [typed, setTyped] = useState("");
  const firstPage = useDocumentsPage(0);
  const own = firstPage.data?.filter((document) => !document.shared).length;
  // The count is sure only when the whole list fits on one page
  const known = firstPage.data !== undefined && firstPage.data.length < DOCUMENTS_PAGE_SIZE;
  const deleted =
    known && own === 0
      ? "Your account is deleted. You have no private documents."
      : `Your account and ${known && own !== undefined ? `your ${plural(own, "private document", "private documents")}` : "your private documents"} are deleted.`;

  const remove = useMutation({
    mutationFn: async () => {
      await api.users.remove(user.id);
      await api.auth.logout(); // the account is gone; this clears its cookies in this browser
    },
    onSuccess: () => window.location.replace("/"), // a full load, for the reason in hooks/use-logout.ts
  });

  const close = () => {
    setTyped("");
    remove.reset();
    onClose();
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (typed.trim() === user.username && !remove.isPending) remove.mutate();
  };

  return (
    <Dialog open={open} onClose={close} labelledBy="delete-title" describedBy="delete-text">
      <form className="grid gap-5" onSubmit={submit} noValidate>
        <div>
          <h2 id="delete-title" className="text-xl">
            Delete your account?
          </h2>
          <p id="delete-text" className="mt-2 text-sm text-muted">
            {deleted} This can&apos;t be undone.
          </p>
        </div>
        {remove.isError ? (
          <p className="alert alert-danger text-sm" role="alert">
            {remove.error.message}
          </p>
        ) : null}
        <div className="field">
          <label className="label" htmlFor="confirm-username">
            Type your username, <b className="font-semibold">{user.username}</b>, to confirm
          </label>
          <input
            className="input"
            id="confirm-username"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn btn-danger" aria-disabled={typed.trim() !== user.username || remove.isPending}>
            {remove.isPending ? <span className="spinner" aria-hidden="true" /> : null}
            {remove.isPending ? "Deleting" : "Delete account"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
