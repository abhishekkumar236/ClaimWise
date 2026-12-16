"use client";

import { Calendar, Columns2, FileText, Info, ListChecks, ListOrdered, TextSearch, TrendingUp, Upload, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { BlockedMessage, ErrorMessage, ReplyMessage, errorHeading, messageHeading } from "@/components/ask/ask-messages";
import { ResultLayout } from "@/components/ask/result-layouts";
import { useAsk } from "@/components/ask/use-ask";
import { DOCUMENTS_PAGE_SIZE, useDocumentsPage } from "@/hooks/use-documents";
import { useToday } from "@/hooks/use-today";
import type { Intent } from "@/lib/api/types";
import type { AskState } from "@/lib/ask/ask-state";
import { formatDate, plural } from "@/lib/format";
import { pendingQuestion } from "@/lib/pending-question";

const INTENTS: Record<Intent, { label: string; icon: LucideIcon }> = {
  lookup: { label: "Look up a rule", icon: TextSearch },
  howto: { label: "How to do something", icon: ListOrdered },
  eligibility: { label: "Can I…?", icon: ListChecks },
  comparison: { label: "Compare", icon: Columns2 },
  trend: { label: "What changed", icon: TrendingUp },
};

const SUGGESTIONS = [
  "Is cataract surgery covered in my first year?",
  "How do I make a cashless claim?",
  "I'm 62 and have diabetes. Can I buy this plan?",
  "Room rent: version 1 against version 2",
  "How has the pre-existing disease waiting period changed?",
];

const STEPS = [
  { id: "planning", label: "Understanding the question" },
  { id: "searching", label: "Searching the documents" },
  { id: "done", label: "Showing clauses" },
] as const;

// The Ask screen: the question box at the top, and under it the answer as the stream builds it (round 2 design).
// Each question replaces the last; the API keeps no history.
export function AskScreen() {
  const { state, ask, blocked } = useAsk();
  const today = useToday();
  const [asOf, setAsOf] = useState<string | null>(null); // null: today, and the server decides what today is
  const input = useRef<HTMLInputElement>(null);
  const documents = useDocumentsPage(0);
  const busy = state.step === "planning" || state.step === "searching";

  const send = (question: string, date: string | null = asOf) => {
    const text = question.trim();
    if (!text || busy || blocked) {
      input.current?.focus();
      return;
    }
    if (input.current) input.current.value = text;
    void ask(text, date);
  };

  // D42: a question carried from the marketing page is asked once, then forgotten. In a timer, so React's
  // development double-mount (which cancels the first timer) can't ask it twice or cancel it half-way.
  useEffect(() => {
    const carried = pendingQuestion.read();
    if (!carried) return;
    const timer = setTimeout(() => {
      pendingQuestion.clear();
      if (input.current) input.current.value = carried;
      void ask(carried, null);
    }, 0);
    return () => clearTimeout(timer);
  }, [ask]);

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    send(input.current?.value ?? "");
  };

  const onDate = (value: string) => setAsOf(!value || value === today ? null : value);

  const ownDocuments = documents.data?.filter((document) => !document.shared).length;
  const noOwnDocuments = documents.data !== undefined && documents.data.length < DOCUMENTS_PAGE_SIZE && ownDocuments === 0;
  const idle = state.step === "idle";

  return (
    <div className="wrap">
      <div className="mx-auto max-w-[48rem] pt-10 md:pt-14">
        {idle ? (
          <div>
            <h1 className="text-3xl md:text-4xl">Ask about your policies</h1>
            <p className="mt-3 text-muted">
              ClaimWise searches your documents and the shared library of IRDAI rules, and shows the clauses that answer.
            </p>
          </div>
        ) : null}

        <form className="ask mt-8" onSubmit={onSubmit}>
          <label htmlFor="question" className="sr-only">
            Your question
          </label>
          <input
            ref={input}
            id="question"
            name="question"
            className="ask-input"
            type="text"
            maxLength={2000}
            autoComplete="off"
            placeholder="Ask about cover, waiting periods or claims"
          />
          <button type="submit" className="btn btn-primary btn-lg" aria-disabled={busy || blocked}>
            {busy ? <span className="spinner" aria-hidden="true" /> : null}
            {busy ? "Asking" : "Ask"}
          </button>
        </form>
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          <label className="asof-field">
            <Calendar className="icon size-4" aria-hidden="true" />
            Rules in force on
            <input type="date" id="as-of" name="as_of" required value={asOf ?? today ?? ""} onChange={(event) => onDate(event.target.value)} />
          </label>
          {asOf !== null ? (
            <button type="button" className="link text-sm text-muted" onClick={() => setAsOf(null)}>
              Use today
            </button>
          ) : null}
        </div>

        {idle ? (
          <div className="mt-12 grid gap-8">
            <div>
              <p className="text-sm font-medium">Try a question</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {SUGGESTIONS.map((question) => (
                  <button key={question} type="button" className="suggest" onClick={() => send(question)}>
                    {question}
                  </button>
                ))}
              </div>
            </div>
            {noOwnDocuments ? (
              <div className="alert alert-info">
                <Info className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
                <div>
                  <p className="font-medium">You haven&apos;t uploaded a document yet</p>
                  <p className="mt-0.5 text-muted">
                    Questions search only the shared library of IRDAI rules for now. Upload your policy to ask about your
                    own cover.
                  </p>
                  <Link className="btn btn-secondary btn-sm mt-3" href="/documents/new">
                    <Upload className="icon size-4" aria-hidden="true" />
                    Upload a policy
                  </Link>
                </div>
              </div>
            ) : (
              <div className="well flex items-start gap-3 p-4 text-sm">
                <FileText className="icon mt-0.5 size-4.5 shrink-0 text-muted" aria-hidden="true" />
                <p className="text-muted">
                  Questions search your ready documents and the shared library.{" "}
                  <Link className="link text-ink" href="/documents">
                    Your documents
                  </Link>
                </p>
              </div>
            )}
          </div>
        ) : (
          <Result state={state} today={today} onAsk={(question) => send(question)} onRetry={() => send(state.question, state.asOf)} />
        )}

        <p className="sr-only" role="status">
          {announcement(state)}
        </p>
      </div>
    </div>
  );
}

interface ResultProps {
  state: AskState;
  today: string | null;
  onAsk: (question: string) => void;
  onRetry: () => void;
}

function Result({ state, today, onAsk, onRetry }: ResultProps) {
  const { plan, groups } = state;
  const streaming = state.step === "planning" || state.step === "searching";
  const intent = plan ? (INTENTS[plan.intent] ?? INTENTS.lookup) : null;
  const IntentIcon = intent?.icon;
  const date = state.asOf ?? today;

  return (
    <section className="mt-10 grid gap-8" aria-labelledby="result-question">
      <div className="grid gap-4 border-b border-line pb-6">
        <h1 id="result-question" className="question">
          {state.question}
        </h1>
        {streaming ? (
          <div className="steps">
            {STEPS.map((step, index) => {
              const current = STEPS.findIndex((candidate) => candidate.id === state.step);
              const status = index < current ? "done" : index === current ? "current" : undefined;
              return (
                <span key={step.id} className="step" data-state={status}>
                  <span className="step-dot" />
                  {step.label}
                </span>
              );
            })}
          </div>
        ) : null}
        {groups && !streaming ? <p className="text-sm text-muted">{summary(groups, date)}</p> : null}
        {plan && intent && IntentIcon ? (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="mr-1 inline-flex items-center gap-1.5 font-medium">
              <IntentIcon className="icon size-4" aria-hidden="true" />
              {intent.label}
            </span>
            <span className="text-faint">Searched for</span>
            {plan.groups.map((group) => (
              <span key={group.name} className="chip">
                {group.name}
              </span>
            ))}
          </div>
        ) : null}
        {plan?.fallback ? <p className="text-xs text-faint">The question was searched as written.</p> : null}
      </div>

      <div className="grid gap-6">
        {state.blockedUntil !== null ? (
          <BlockedMessage seconds={state.blockedSeconds} />
        ) : state.error ? (
          <ErrorMessage code={state.error.code} message={state.error.message} onRetry={onRetry} />
        ) : state.message ? (
          <ReplyMessage kind={state.message.kind} text={state.message.text} onAsk={onAsk} />
        ) : groups && plan ? (
          <ResultLayout key={state.run} intent={plan.intent} groups={groups} />
        ) : state.step === "searching" ? (
          [0, 1].map((key) => (
            <div key={key} className="passage" aria-hidden="true">
              <span className="skeleton h-3.5 w-2/5" />
              <span className="skeleton h-4 w-full" />
              <span className="skeleton h-4 w-11/12" />
              <span className="skeleton h-4 w-3/5" />
            </div>
          ))
        ) : null}
      </div>

      {groups && !streaming ? (
        <p className="flex items-start gap-2.5 text-sm text-muted">
          <Info className="icon mt-0.5 size-4 shrink-0 text-faint" aria-hidden="true" />
          ClaimWise shows the matching clauses. Written answers that cite them are coming.
        </p>
      ) : null}
    </section>
  );
}

/** "4 clauses from 1 document. Rules in force on 16 December 2026." */
function summary(groups: AskState["groups"], date: string | null): string {
  const clauses = new Set(groups?.flatMap((group) => group.clauses.map((clause) => clause.chunk_id)));
  const documents = new Set(groups?.flatMap((group) => group.clauses.map((clause) => clause.document_id)));
  const found = `${plural(clauses.size, "clause", "clauses")} from ${plural(documents.size, "document", "documents")}.`;
  return date ? `${found} Rules in force on ${formatDate(date)}.` : found;
}

/** What a screen reader hears as the answer builds up */
function announcement(state: AskState): string {
  if (state.step === "planning") return "Understanding the question";
  if (state.step === "searching") return "Searching the documents";
  if (state.step !== "done") return "";
  if (state.blockedUntil !== null) {
    // Fixed sentences, each said once: announcing the countdown itself would interrupt every second
    if (state.blockedSeconds === 0) return "You can ask again now";
    const until = new Date(state.blockedUntil).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
    return `Asking is paused until ${until}`;
  }
  if (state.error) return errorHeading(state.error.code);
  if (state.message) return messageHeading(state.message.kind);
  if (state.groups) return summary(state.groups, state.asOf);
  return "";
}
