"use client";

import { MessageCircle, X } from "lucide-react";
import { pendingQuestion, usePendingQuestion } from "@/lib/pending-question";

/** The question typed on the marketing page (D42), with a way to drop it. Nothing shows when there isn't one. */
export function CarriedQuestion({ when }: { when: string }) {
  const question = usePendingQuestion();
  if (!question) return null;

  const remove = () => {
    pendingQuestion.clear();
    document.querySelector<HTMLInputElement>("main form input")?.focus(); // the box is gone; keep focus useful
  };

  return (
    <div className="carried mt-8">
      <MessageCircle className="icon mt-0.5 size-5" aria-hidden="true" />
      <div className="min-w-0">
        <p className="text-xs font-medium text-muted">Your question</p>
        <p className="mt-1 font-medium break-words">“{question}”</p>
        <p className="mt-1.5 text-xs text-muted">ClaimWise asks it as soon as {when}.</p>
      </div>
      <button type="button" className="btn btn-ghost btn-icon -mt-2.5 -mr-2.5" aria-label="Remove the question" onClick={remove}>
        <X className="icon size-4.5" aria-hidden="true" />
      </button>
    </div>
  );
}
