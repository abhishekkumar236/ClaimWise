import type { CSSProperties } from "react";
import { markTerms } from "@/lib/ask/mark-terms";

/** A clause's text with the matched words marked. React writes the text as text, never as HTML, so a document's
 *  words can't add markup to the page. Each mark sweeps in a little after the one before. */
export function MarkedText({ text, terms, delay = 400 }: { text: string; terms: readonly string[]; delay?: number }) {
  let marks = 0;
  return markTerms(text, terms).map((piece, index) => {
    if (!piece.marked) return piece.text;
    const style = { "--delay": `${delay + marks++ * 90}ms` } as CSSProperties;
    return (
      <mark key={index} className="marker-sweep" style={style}>
        {piece.text}
      </mark>
    );
  });
}
