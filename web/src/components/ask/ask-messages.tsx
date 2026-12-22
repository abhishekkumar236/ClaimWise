import { CircleAlert, Clock, FileQuestionMark, Info, MessageCircle, Search, Upload, type LucideIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import type { MessageKind } from "@/lib/api/types";
import { plural } from "@/lib/format";

// What shows instead of clauses. The texts in `text` are the API's own (retrieval/replies.py); the headings and
// actions are the web app's.

type Tone = "alert-neutral" | "alert-info" | "alert-warning" | "alert-danger";

export const EXAMPLE_QUESTIONS = ["Is cataract surgery covered in my first year?", "How do I make a cashless claim?"];

function Message({ tone, icon: Icon, heading, children, actions }: {
  tone: Tone;
  icon: LucideIcon;
  heading: string;
  children: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className={`alert ${tone}`}>
      <Icon className="icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{heading}</p>
        <div className="mt-0.5 text-muted">{children}</div>
        {actions ? <div className="mt-3 flex flex-wrap gap-2">{actions}</div> : null}
      </div>
    </div>
  );
}

const KINDS: Record<MessageKind, { tone: Tone; icon: LucideIcon; heading: string }> = {
  greeting: { tone: "alert-neutral", icon: MessageCircle, heading: "Ask a question about insurance" },
  out_of_scope: { tone: "alert-neutral", icon: Info, heading: "That's outside insurance" },
  refused: { tone: "alert-neutral", icon: Info, heading: "ClaimWise can't help with that" },
  not_found: { tone: "alert-info", icon: Search, heading: "No matching clauses" },
  not_answered: { tone: "alert-info", icon: FileQuestionMark, heading: "No answer in these clauses" },
};

export function messageHeading(kind: MessageKind): string {
  return KINDS[kind]?.heading ?? KINDS.out_of_scope.heading;
}

interface ReplyMessageProps {
  kind: MessageKind;
  text: string;
  onAsk: (question: string) => void;
  onUpload?: () => void; // the question box's paperclip (D52); without it, a link to the upload page
}

export function ReplyMessage({ kind, text, onAsk, onUpload }: ReplyMessageProps) {
  const look = KINDS[kind] ?? KINDS.out_of_scope;
  if (kind === "not_answered") return <Message {...look}>{text}</Message>; // the closest clauses follow it
  if (kind === "not_found") {
    const label = (
      <>
        <Upload className="icon size-4" aria-hidden="true" />
        Upload a document
      </>
    );
    return (
      <Message
        {...look}
        actions={
          onUpload ? (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onUpload}>
              {label}
            </button>
          ) : (
            <Link className="btn btn-secondary btn-sm" href="/documents/new">
              {label}
            </Link>
          )
        }
      >
        {text} Try other words, check the date the rules are read on, or upload the document this is about.
      </Message>
    );
  }
  return (
    <Message
      {...look}
      actions={EXAMPLE_QUESTIONS.map((question) => (
        <button key={question} type="button" className="suggest" onClick={() => onAsk(question)}>
          {question}
        </button>
      ))}
    >
      {text}
    </Message>
  );
}

const ERRORS: Record<string, { heading: string; text?: string }> = {
  search_unavailable: { heading: "Search isn't available right now", text: "Your question was kept. Try again in a minute." },
  internal_error: { heading: "Something went wrong" },
  network_error: { heading: "The question couldn't be sent" },
  stream_cut: { heading: "The answer didn't arrive" },
};

export function errorHeading(code: string): string {
  return ERRORS[code]?.heading ?? "Something went wrong";
}

export function ErrorMessage({ code, message, onRetry }: { code: string; message: string; onRetry: () => void }) {
  const known = ERRORS[code];
  return (
    <Message
      tone="alert-danger"
      icon={CircleAlert}
      heading={errorHeading(code)}
      actions={
        <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
          Try again
        </button>
      }
    >
      {known?.text ?? message}
    </Message>
  );
}

/** The answer couldn't be written (answer_unavailable); the clauses it was to be written from stay below (D57) */
export function AnswerUnavailableMessage({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Message
      tone="alert-warning"
      icon={CircleAlert}
      heading="No written answer this time"
      actions={
        <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
          Try again
        </button>
      }
    >
      {message || "ClaimWise couldn't write an answer this time. The clauses it found are below."}
    </Message>
  );
}

/** 429: asking is paused. The box stays readable but can't send until the time is up. */
export function BlockedMessage({ seconds }: { seconds: number }) {
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return (
    <Message tone="alert-warning" icon={Clock} heading="Asking is paused">
      <p>Too many refused questions. Please wait before asking again.</p>
      <p className="mt-2 text-sm font-medium text-ink tabular-nums">
        {seconds > 0 ? (
          <>
            You can ask again in <span aria-hidden="true">{`${minutes}:${String(rest).padStart(2, "0")}`}</span>
            {/* "13:41" read aloud sounds like a time of day */}
            <span className="sr-only">{`${plural(minutes, "minute", "minutes")} ${plural(rest, "second", "seconds")}`}</span>
          </>
        ) : (
          "You can ask again now."
        )}
      </p>
    </Message>
  );
}
