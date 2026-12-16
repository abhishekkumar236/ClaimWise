"use client";

import { CircleAlert, Eye, EyeOff } from "lucide-react";
import { useState, type InputHTMLAttributes, type ReactNode } from "react";

// A labelled input with its hint and error. The error replaces the hint, and the input points at whichever is
// showing (aria-describedby), so a screen reader reads the message with the field.

type InputProps = Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "className">;

interface FieldProps extends InputProps {
  id: string;
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  inputClassName?: string;
}

export function FieldError({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <p className="field-error" id={id}>
      <CircleAlert className="icon mt-px size-3.5 shrink-0" aria-hidden="true" />
      <span>{children}</span>
    </p>
  );
}

function describedBy(id: string, hint: ReactNode, error: string | null | undefined): string | undefined {
  if (error) return `${id}-error`;
  return hint ? `${id}-hint` : undefined;
}

export function TextField({ id, label, hint, error, inputClassName = "", ...input }: FieldProps) {
  return (
    <div className="field">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <input
        {...input}
        id={id}
        className={`input ${inputClassName}`}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy(id, hint, error)}
      />
      {error ? <FieldError id={`${id}-error`}>{error}</FieldError> : hint ? <p className="hint" id={`${id}-hint`}>{hint}</p> : null}
    </div>
  );
}

/** A password input with a button that shows or hides what was typed. */
export function PasswordField({ id, label, hint, error, ...input }: Omit<FieldProps, "type" | "inputClassName">) {
  const [visible, setVisible] = useState(false);
  const Icon = visible ? EyeOff : Eye;
  return (
    <div className="field">
      <label className="label" htmlFor={id}>
        {label}
      </label>
      <div className="input-wrap">
        <input
          {...input}
          id={id}
          type={visible ? "text" : "password"}
          className="input"
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy(id, hint, error)}
        />
        <button
          type="button"
          className="input-action"
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
          aria-controls={id}
          onClick={() => setVisible(!visible)}
        >
          <Icon className="icon size-5" aria-hidden="true" />
        </button>
      </div>
      {error ? <FieldError id={`${id}-error`}>{error}</FieldError> : hint ? <p className="hint" id={`${id}-hint`}>{hint}</p> : null}
    </div>
  );
}
