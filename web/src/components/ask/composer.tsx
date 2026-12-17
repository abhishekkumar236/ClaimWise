"use client";

import { ArrowUp, Calendar, Paperclip } from "lucide-react";
import type { FormEvent, KeyboardEvent, ReactNode, Ref } from "react";

interface ComposerProps {
  inputRef: Ref<HTMLTextAreaElement>;
  busy: boolean; // a question is being answered
  blocked: boolean; // 429: asking is paused
  asOf: string | null; // the date the rules are read on; null = today, decided by the server
  today: string | null;
  onAsOf: (date: string | null) => void;
  onSend: () => void;
  onUpload: () => void; // the paperclip: opens the file picker
  children?: ReactNode; // upload chips, shown above the text
}

/** The question box at the bottom of Ask (D52): stays in place while the thread scrolls above it. Enter asks,
 *  Shift+Enter starts a new line. */
export function Composer({ inputRef, busy, blocked, asOf, today, onAsOf, onSend, onUpload, children }: ComposerProps) {
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSend();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // Not while an input method is composing: Hindi and other keyboards use Enter to pick a word
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    onSend();
  };

  const onDate = (value: string) => onAsOf(!value || value === today ? null : value);

  return (
    <div className="composer">
      <form className="composer-box" onSubmit={submit}>
        {children ? <div className="flex flex-wrap gap-2 px-1 pt-1">{children}</div> : null}
        <label htmlFor="question" className="sr-only">
          Your question
        </label>
        <textarea
          ref={inputRef}
          id="question"
          name="question"
          className="composer-input"
          rows={1}
          maxLength={2000}
          autoComplete="off"
          placeholder={blocked ? "Asking is paused for a moment" : "Ask about cover, waiting periods or claims"}
          onKeyDown={onKeyDown}
        />
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" className="btn btn-ghost btn-icon" aria-label="Upload a document" title="Upload a document" onClick={onUpload}>
            <Paperclip className="icon size-4.5" aria-hidden="true" />
          </button>
          <label className="composer-date" title="Questions are answered with the rules in force on this date">
            <Calendar className="icon size-4 shrink-0" aria-hidden="true" />
            <span className="sr-only sm:not-sr-only">Rules in force on</span>
            <input type="date" id="as-of" name="as_of" required value={asOf ?? today ?? ""} onChange={(event) => onDate(event.target.value)} />
          </label>
          {asOf !== null ? (
            <button type="button" className="link px-1 text-xs text-muted" onClick={() => onAsOf(null)}>
              Use today
            </button>
          ) : null}
          <button type="submit" className="btn btn-primary ml-auto" aria-disabled={busy || blocked}>
            {busy ? <span className="spinner" aria-hidden="true" /> : <ArrowUp className="icon size-4" aria-hidden="true" />}
            {busy ? "Asking" : "Ask"}
          </button>
        </div>
      </form>
      <p className="mt-2 px-1 text-center text-xs text-faint">
        Searches your ready documents and the shared library of IRDAI rules.
      </p>
    </div>
  );
}
