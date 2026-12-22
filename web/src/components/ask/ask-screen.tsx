"use client";

import { Columns2, ListChecks, ListOrdered, TextSearch, TrendingUp, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState, type Ref } from "react";
import { Answer } from "@/components/ask/answer";
import {
  AnswerUnavailableMessage,
  BlockedMessage,
  ErrorMessage,
  ReplyMessage,
  errorHeading,
  messageHeading,
} from "@/components/ask/ask-messages";
import { Composer } from "@/components/ask/composer";
import { UploadChip, UploadDialog } from "@/components/ask/composer-upload";
import { ResultLayout, clauseId } from "@/components/ask/result-layouts";
import { useAsk } from "@/components/ask/use-ask";
import { useToday } from "@/hooks/use-today";
import type { DocumentDetail, Intent } from "@/lib/api/types";
import type { AskState } from "@/lib/ask/ask-state";
import { ACCEPT } from "@/lib/files";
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
  { id: "writing", label: "Writing the answer" },
  { id: "done", label: "Done" },
] as const;

/** Still streaming: the steps line shows, and the box waits */
const isStreaming = (state: AskState) =>
  state.step === "planning" || state.step === "searching" || state.step === "writing";

// Questions that were searched count as earlier questions for a follow-up (D60). Not a greeting, a refusal (sending it
// again would earn another strike) or a failure.
const SEARCHED = new Set(["answer", "results", "not_found"]);
const MAX_EARLIER = 3;

interface Upload {
  id: string;
  title: string;
}

// The Ask screen (D52): a thread of questions and their clauses, newest at the bottom, and the question box fixed
// under it, so the eye stays where the result arrives and the next question is typed. The thread lives in this page
// only: a reload starts fresh, and the API keeps no history.
export function AskScreen() {
  const { state, ask, blocked } = useAsk();
  const today = useToday();
  const [past, setPast] = useState<AskState[]>([]); // finished questions, oldest first
  const [asOf, setAsOf] = useState<string | null>(null); // null: today, and the server decides what today is
  const [picked, setPicked] = useState<File | null>(null); // the file waiting in the upload dialog
  const [uploads, setUploads] = useState<Upload[]>([]); // chips in the box
  const input = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const latest = useRef<HTMLElement>(null);
  const busy = isStreaming(state);

  /** `previous` given: "Try again" with what the question was first sent with. Otherwise the last searched questions
   *  of this screen, as typed (never the answers): the thread lives in this page only. */
  const send = (question: string, date: string | null = asOf, previous?: string[]) => {
    const text = question.trim();
    if (!text || busy || blocked) {
      input.current?.focus();
      return;
    }
    const earlier =
      previous ??
      [...past, state]
        .filter((run) => run.step === "done" && run.outcome !== null && SEARCHED.has(run.outcome))
        .map((run) => run.question)
        .slice(-MAX_EARLIER);
    if (state.step !== "idle") setPast((runs) => [...runs, state]); // the finished question moves up the thread
    if (input.current) input.current.value = "";
    void ask(text, date, earlier);
  };

  // D42: a question carried from the marketing page is asked once, then forgotten. In a timer, so React's
  // development double-mount (which cancels the first timer) can't ask it twice or cancel it half-way.
  useEffect(() => {
    const carried = pendingQuestion.read();
    if (!carried) return;
    const timer = setTimeout(() => {
      pendingQuestion.clear();
      void ask(carried, null);
    }, 0);
    return () => clearTimeout(timer);
  }, [ask]);

  // A new question moves to the top of the screen, so its clauses fill the space under it
  useEffect(() => {
    if (state.run === 0) return;
    const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    latest.current?.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
  }, [state.run]);

  const openPicker = () => picker.current?.click();

  const onUploaded = (document: DocumentDetail) => {
    setPicked(null);
    setUploads((list) => [...list.filter((item) => item.id !== document.id), { id: document.id, title: document.title }]);
    input.current?.focus();
  };

  const empty = state.step === "idle" && past.length === 0;
  const runProps = { today, onAsk: (question: string) => send(question), onUpload: openPicker };

  return (
    <div className="ask-page wrap">
      <div className="mx-auto flex w-full max-w-[48rem] flex-1 flex-col">
        {empty ? (
          // Takes the free space above the box and sits in its middle (D52); the box itself never moves
          <div className="flex flex-1 flex-col justify-center pt-10">
            <h1 className="text-3xl md:text-4xl">Ask about your policies</h1>
            <p className="mt-3 text-muted">
              ClaimWise searches your documents and the shared library of IRDAI rules, and shows the clauses that answer.
              Add your own policy with the paperclip.
            </p>
            <p className="mt-8 text-sm font-medium">Try a question</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {SUGGESTIONS.map((question) => (
                <button key={question} type="button" className="suggest" onClick={() => send(question)}>
                  {question}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="grid pt-8 md:pt-10">
            <h1 className="sr-only">Ask</h1>
            {past.map((run, index) => (
              <Run
                key={run.run}
                state={run}
                live={false}
                first={index === 0}
                {...runProps}
                onRetry={() => send(run.question, run.asOf, run.previous)}
              />
            ))}
            <Run
              key={state.run}
              ref={latest}
              state={state}
              live
              first={past.length === 0}
              tall={past.length > 0}
              {...runProps}
              onRetry={() => send(state.question, state.asOf, state.previous)}
            />
          </div>
        )}

        <Composer
          inputRef={input}
          busy={busy}
          blocked={blocked}
          asOf={asOf}
          today={today}
          onAsOf={setAsOf}
          onSend={() => send(input.current?.value ?? "")}
          onUpload={openPicker}
        >
          {uploads.length > 0
            ? uploads.map((upload) => (
                <UploadChip
                  key={upload.id}
                  documentId={upload.id}
                  title={upload.title}
                  onHide={() => setUploads((list) => list.filter((item) => item.id !== upload.id))}
                />
              ))
            : null}
        </Composer>
      </div>

      <input
        ref={picker}
        type="file"
        accept={ACCEPT}
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = ""; // picking the same file again still counts as a change
          if (file) setPicked(file);
        }}
      />
      <UploadDialog
        key={picked ? `${picked.name}:${picked.size}:${picked.lastModified}` : "none"}
        file={picked}
        onChooseAgain={openPicker}
        onClose={() => setPicked(null)}
        onUploaded={onUploaded}
      />

      <p className="sr-only" role="status">
        {announcement(state)}
      </p>
    </div>
  );
}

interface RunProps {
  state: AskState;
  live: boolean; // the newest question: its steps show, and its pause countdown runs
  first: boolean;
  tall?: boolean; // tall enough to be scrolled to the top of the screen, under the earlier questions
  today: string | null;
  onAsk: (question: string) => void;
  onRetry: () => void;
  onUpload: () => void;
  ref?: Ref<HTMLElement>;
}

/** One question and what came back for it */
function Run({ state, live, first, tall = false, today, onAsk, onRetry, onUpload, ref }: RunProps) {
  const { plan, groups } = state;
  const streaming = isStreaming(state);
  const [target, setTarget] = useState<number | null>(null); // the clause a citation just pointed at
  const intent = plan ? (INTENTS[plan.intent] ?? INTENTS.lookup) : null;
  const IntentIcon = intent?.icon;
  const date = state.asOf ?? today;
  const headingId = `question-${state.run}`;
  const sourceCount = new Set(groups?.flatMap((group) => group.clauses.map((clause) => clause.number))).size;
  const answerFailed = state.error?.code === "answer_unavailable";
  const notAnswered = state.message?.kind === "not_answered";
  const searchedAs = plan?.standalone_question?.trim();

  /** [n] in the answer: show clause n (a hidden one too), light it up, and move focus to it. The target is cleared
   *  for one frame first, so pressing the same [n] again plays the light again. */
  const onCite = (n: number) => {
    setTarget(null);
    requestAnimationFrame(() => {
      setTarget(n);
      requestAnimationFrame(() => {
        const element = document.getElementById(clauseId(state.run, n));
        const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
        element?.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
        element?.focus({ preventScroll: true });
      });
    });
  };

  return (
    <section
      ref={ref}
      className={`grid content-start gap-8 ${first ? "" : "mt-12 border-t border-line pt-12"} ${tall ? "min-h-[calc(100dvh-18rem)] md:min-h-[calc(100dvh-14rem)]" : ""}`}
      aria-labelledby={headingId}
    >
      <div className="grid gap-4 border-b border-line pb-6">
        <h2 id={headingId} className="question break-words">
          {state.question}
        </h2>
        {searchedAs && searchedAs !== state.question ? (
          <p className="text-sm text-muted">Searched as: {searchedAs}</p>
        ) : null}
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
        {plan?.fallback ? (
          <p className="text-xs text-faint">The question was searched as written, without a written answer.</p>
        ) : null}
      </div>

      <div className="grid gap-6">
        {state.blockedUntil !== null ? (
          <BlockedMessage seconds={live ? state.blockedSeconds : 0} />
        ) : state.error && !answerFailed ? (
          <ErrorMessage code={state.error.code} message={state.error.message} onRetry={onRetry} />
        ) : state.message && !(notAnswered && groups && plan) ? (
          <ReplyMessage kind={state.message.kind} text={state.message.text} onAsk={onAsk} onUpload={onUpload} />
        ) : groups && plan ? (
          <>
            {notAnswered && state.message ? (
              <ReplyMessage kind="not_answered" text={state.message.text} onAsk={onAsk} onUpload={onUpload} />
            ) : answerFailed ? (
              <AnswerUnavailableMessage message={state.error?.message ?? ""} onRetry={onRetry} />
            ) : state.answer || state.step === "writing" ? (
              <Answer
                text={state.answer}
                writing={state.step === "writing"}
                citations={state.citations}
                sourceCount={sourceCount}
                onCite={onCite}
              />
            ) : null}
            {notAnswered ? (
              <h2 className="group-title">Closest clauses found (they don&apos;t answer the question)</h2>
            ) : state.answer || state.step === "writing" || answerFailed ? (
              <h2 className="group-title">Sources</h2>
            ) : null}
            <ResultLayout
              key={state.run}
              intent={plan.intent}
              groups={groups}
              run={state.run}
              target={target}
            />
          </>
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
  if (state.step === "writing") return "Writing the answer";
  if (state.step !== "done") return "";
  if (state.blockedUntil !== null) {
    // Fixed sentences, each said once: announcing the countdown itself would interrupt every second
    if (state.blockedSeconds === 0) return "You can ask again now";
    const until = new Date(state.blockedUntil).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
    return `Asking is paused until ${until}`;
  }
  if (state.error?.code === "answer_unavailable") return "No written answer this time. The clauses found are shown";
  if (state.error) return errorHeading(state.error.code);
  if (state.message) return messageHeading(state.message.kind);
  if (state.answer) return `Answer written. ${summary(state.groups, state.asOf)}`;
  if (state.groups) return summary(state.groups, state.asOf);
  return "";
}
