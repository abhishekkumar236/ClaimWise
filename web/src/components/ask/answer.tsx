import { CircleAlert, Scissors } from "lucide-react";
import { Fragment } from "react";
import type { Citations } from "@/lib/api/types";
import { parseAnswer, type Inline } from "@/lib/ask/answer-text";

// The written answer (R2 design 10): plain text drawn as React text, never as HTML (D61), with each [n] a button that
// takes the reader to clause n.

interface AnswerProps {
  text: string;
  writing: boolean; // still streaming
  citations: Citations | null; // after the answer
  sourceCount: number; // the clauses in the results
  onCite: (n: number) => void;
}

export function Answer({ text, writing, citations, sourceCount, onCite }: AnswerProps) {
  // Before the citations event, any number of a shown clause is a link; after it, only the ones the server checked
  const valid = (n: number) => (citations ? citations.cited.includes(n) : n >= 1 && n <= sourceCount);
  const blocks = parseAnswer(text);

  const parts = (inline: Inline[]) =>
    inline.map((part, index) =>
      part.type === "text" ? (
        <Fragment key={index}>{part.text}</Fragment>
      ) : part.numbers.every(valid) ? (
        <Fragment key={index}>
          {part.numbers.map((n) => (
            <button key={n} type="button" className="cite" aria-label={`Clause ${n}`} onClick={() => onCite(n)}>
              {n}
            </button>
          ))}
        </Fragment>
      ) : (
        <Fragment key={index}>{part.raw}</Fragment>
      ),
    );

  return (
    <section className="answer" aria-label="Answer" aria-busy={writing}>
      <p className="answer-label">Answer</p>
      {blocks.length === 0 && writing ? (
        <div className="grid gap-2" aria-hidden="true">
          <span className="skeleton h-4 w-full" />
          <span className="skeleton h-4 w-11/12" />
          <span className="skeleton h-4 w-3/5" />
        </div>
      ) : (
        <div className="answer-text">
          {blocks.map((block, index) =>
            block.type === "paragraph" ? (
              <p key={index}>{parts(block.parts)}</p>
            ) : (
              <ul key={index}>
                {block.items.map((item, itemIndex) => (
                  <li key={itemIndex}>{parts(item)}</li>
                ))}
              </ul>
            ),
          )}
        </div>
      )}
      {!writing && citations?.uncited ? (
        <p className="answer-note">
          <CircleAlert className="icon mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
          This answer doesn&apos;t point to a clause. Check the clauses below.
        </p>
      ) : null}
      {!writing && citations?.cut_short ? (
        <p className="answer-note">
          <Scissors className="icon mt-0.5 size-4 shrink-0 text-faint" aria-hidden="true" />
          The answer was cut short.
        </p>
      ) : null}
    </section>
  );
}
