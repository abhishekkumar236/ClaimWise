"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { MarkedText } from "@/components/ui/marked-text";
import type { Clause } from "@/lib/ask/ask-state";
import { inForce } from "@/lib/format";

/** One matching clause: its document (a link), version and dates, then the text with the matched words marked.
 *  Long clauses are cut at 6 lines, with a button to show the rest only when something is cut. */
export function Passage({ clause, delay }: { clause: Clause; delay: number }) {
  const quote = useRef<HTMLParagraphElement>(null);
  const [cut, setCut] = useState(false);
  const [open, setOpen] = useState(false);

  // Measured by the browser after layout, and again when the width changes (a phone turned sideways)
  useEffect(() => {
    const element = quote.current;
    if (!element || open) return;
    const observer = new ResizeObserver(() => setCut(element.scrollHeight > element.clientHeight + 2));
    observer.observe(element);
    return () => observer.disconnect();
  }, [open]);

  return (
    <article className="passage">
      <div className="passage-head">
        <Link className="passage-title rounded-sm hover:underline" href={`/documents/${clause.document_id}`}>
          {clause.title}
        </Link>
        <span className="badge badge-neutral">Version {clause.version_number}</span>
        <span className="passage-meta">{inForce(clause.effective_from, clause.effective_to)}</span>
      </div>
      <p ref={quote} className={`passage-quote ${open ? "" : "line-clamp-6"}`}>
        <MarkedText text={clause.text} terms={clause.terms} delay={delay} />
      </p>
      {cut || open ? (
        <div className="passage-foot">
          <button type="button" className="link cursor-pointer" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Show less" : "Show the whole clause"}
          </button>
        </div>
      ) : null}
    </article>
  );
}
