"use client";

import { useRouter } from "next/navigation";
import { useRef } from "react";
import { useSessionHint } from "@/hooks/use-session-hint";
import { pendingQuestion } from "@/lib/pending-question";

const EXAMPLES = [
  { text: "Waiting period for diabetes" },
  { text: "How do I make a cashless claim?" },
  { text: "क्या कमरे के किराए की कोई सीमा है?", lang: "hi" },
];

interface AskBoxProps {
  id: string;
  placeholder: string;
  className?: string;
  examples?: boolean;
}

/** The marketing page's question box (D42): the question waits in this tab, then signup, then Ask asks it.
 *  Already logged in (D51): straight to Ask, which asks it. */
export function AskBox({ id, placeholder, className = "", examples = false }: AskBoxProps) {
  const router = useRouter();
  const session = useSessionHint();
  const input = useRef<HTMLInputElement>(null);

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const question = input.current?.value.trim() ?? "";
    if (!question) {
      input.current?.focus();
      return;
    }
    pendingQuestion.save(question);
    router.push(session ? "/ask" : "/signup");
  };

  const fill = (text: string) => {
    if (!input.current) return;
    input.current.value = text;
    input.current.focus();
  };

  return (
    <>
      <form className={`ask ${className}`} onSubmit={submit}>
        <label htmlFor={id} className="sr-only">
          Your question
        </label>
        <input
          ref={input}
          id={id}
          name="question"
          className="ask-input"
          type="text"
          maxLength={2000}
          autoComplete="off"
          placeholder={placeholder}
        />
        <button type="submit" className="btn btn-primary btn-lg">
          Ask
        </button>
      </form>
      {examples ? (
        <div className="mt-3 flex flex-wrap items-center gap-2" aria-label="Example questions">
          <span className="mr-1 text-sm text-faint">Try</span>
          {EXAMPLES.map((example) => (
            <button key={example.text} type="button" className="suggest" lang={example.lang} onClick={() => fill(example.text)}>
              {example.text}
            </button>
          ))}
        </div>
      ) : null}
    </>
  );
}
