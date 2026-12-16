import { CircleAlert } from "lucide-react";

export interface FormAlertText {
  title: string;
  text: string;
}

/** A problem with the whole form (wrong password, no connection), above the fields. */
export function FormAlert({ alert }: { alert: FormAlertText | null }) {
  if (!alert) return null;
  return (
    <div className="alert alert-danger mt-8" role="alert">
      <CircleAlert className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
      <div>
        <p className="font-medium">{alert.title}</p>
        <p className="mt-0.5 text-muted">{alert.text}</p>
      </div>
    </div>
  );
}

/** aria-disabled, not disabled: a focused button that becomes disabled drops keyboard focus to the page body, so
 *  after "Wrong password" Tab would start again at the top. The form ignores a submit while busy instead. */
export function SubmitButton({ busy, label, busyLabel }: { busy: boolean; label: string; busyLabel: string }) {
  return (
    <button type="submit" className="btn btn-primary btn-lg mt-1 w-full" aria-disabled={busy} aria-busy={busy}>
      {busy ? <span className="spinner" aria-hidden="true" /> : null}
      {busy ? busyLabel : label}
    </button>
  );
}
