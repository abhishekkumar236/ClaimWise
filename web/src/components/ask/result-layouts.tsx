"use client";

import { useState } from "react";
import { Passage } from "@/components/ask/passage";
import type { Intent } from "@/lib/api/types";
import type { Clause, ClauseGroup } from "@/lib/ask/ask-state";
import { formatDate } from "@/lib/format";

// One layout per kind of question (D31's intents), as designed in round 2. Marks sweep in one after another:
// each clause starts a little later than the one before.
const delayFor = (position: number) => 150 + position * 120;

/** The element id of clause n of a question: the run number keeps ids unique down the thread */
export const clauseId = (run: number, n: number) => `clause-${run}-${n}`;

/** Which question the clauses belong to, and the clause a citation just pointed at */
interface Jump {
  run: number;
  target: number | null;
}

function NumberedPassage({ clause, delay, jump }: { clause: Clause; delay: number; jump: Jump }) {
  return (
    <Passage
      clause={clause}
      delay={delay}
      id={clauseId(jump.run, clause.number)}
      targeted={jump.target === clause.number}
    />
  );
}

function GroupHead({ group }: { group: ClauseGroup }) {
  return (
    <h2 className="group-title">
      {group.name}
      {group.period ? (
        <span className="block font-normal text-faint">
          {formatDate(group.period.from)} to {formatDate(group.period.to)}
        </span>
      ) : null}
    </h2>
  );
}

/** The clauses of every group, each once (a clause can match two groups of the same plan). */
function allClauses(groups: ClauseGroup[]): Clause[] {
  const seen = new Set<string>();
  return groups.flatMap((group) => group.clauses).filter((clause) => !seen.has(clause.chunk_id) && seen.add(clause.chunk_id));
}

function NoneFound() {
  return <p className="text-sm text-muted">No matching clause for this part.</p>;
}

/** Look up: the best matches first; more than 3 wait behind a button, unless a citation points at one of them. */
function LookupLayout({ groups, jump }: { groups: ClauseGroup[]; jump: Jump }) {
  const [all, setAll] = useState(false);
  const clauses = allClauses(groups);
  const hidden = clauses.length - 3;
  const showing = all || (jump.target !== null && clauses.findIndex((clause) => clause.number === jump.target) >= 3);
  return (
    <>
      {(showing ? clauses : clauses.slice(0, 3)).map((clause, index) => (
        <NumberedPassage key={clause.chunk_id} clause={clause} delay={delayFor(index)} jump={jump} />
      ))}
      {!showing && hidden > 0 ? (
        <button type="button" className="btn btn-secondary w-fit" onClick={() => setAll(true)}>
          Show {hidden} more {hidden === 1 ? "clause" : "clauses"}
        </button>
      ) : null}
    </>
  );
}

/** How-to: the steps in the order the server sends them, which is reading order (best document first, then
 *  chunk_index), numbered because they are a sequence. Not re-sorted here: the clause numbers [n] follow this order. */
function HowtoLayout({ groups, jump }: { groups: ClauseGroup[]; jump: Jump }) {
  const steps = allClauses(groups);
  return (
    <ol className="grid gap-5">
      {steps.map((clause, index) => (
        <li key={clause.chunk_id} className="flex gap-4">
          <span className="step-no mt-4">{index + 1}</span>
          <div className="min-w-0 flex-1">
            <NumberedPassage clause={clause} delay={delayFor(index)} jump={jump} />
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Can I…?: one group per condition the question mentions. */
function EligibilityLayout({ groups, jump }: { groups: ClauseGroup[]; jump: Jump }) {
  return groups.map((group, groupIndex) => (
    <section key={group.name} className="grid gap-3">
      <GroupHead group={group} />
      {group.clauses.length === 0 ? <NoneFound /> : null}
      {group.clauses.map((clause, index) => (
        <NumberedPassage key={clause.chunk_id} clause={clause} delay={delayFor(groupIndex * 2 + index)} jump={jump} />
      ))}
    </section>
  ));
}

/** Compare: the sides next to each other from md up. */
function ComparisonLayout({ groups, jump }: { groups: ClauseGroup[]; jump: Jump }) {
  return (
    <div className="grid gap-6 md:grid-cols-2">
      {groups.map((group, groupIndex) => (
        <section key={group.name} className="grid content-start gap-3">
          <GroupHead group={group} />
          {group.clauses.length === 0 ? <NoneFound /> : null}
          {group.clauses.map((clause) => (
            <NumberedPassage key={clause.chunk_id} clause={clause} delay={150 + groupIndex * 200} jump={jump} />
          ))}
        </section>
      ))}
    </div>
  );
}

/** What changed: the periods on a line, oldest first. */
function TrendLayout({ groups, jump }: { groups: ClauseGroup[]; jump: Jump }) {
  return (
    <div className="grid">
      {groups.map((group, groupIndex) => (
        <section key={group.name} className="period">
          <span className="period-dot" />
          <GroupHead group={group} />
          {group.clauses.length === 0 ? <NoneFound /> : null}
          {group.clauses.map((clause, index) => (
            <NumberedPassage key={clause.chunk_id} clause={clause} delay={delayFor(groupIndex * 2 + index)} jump={jump} />
          ))}
        </section>
      ))}
    </div>
  );
}

interface ResultLayoutProps {
  intent: Intent;
  groups: ClauseGroup[];
  run: number;
  target: number | null; // the clause a citation just pointed at
}

export function ResultLayout({ intent, groups, run, target }: ResultLayoutProps) {
  const jump = { run, target };
  switch (intent) {
    case "howto":
      return <HowtoLayout groups={groups} jump={jump} />;
    case "eligibility":
      return <EligibilityLayout groups={groups} jump={jump} />;
    case "comparison":
      return <ComparisonLayout groups={groups} jump={jump} />;
    case "trend":
      return <TrendLayout groups={groups} jump={jump} />;
    default:
      return <LookupLayout groups={groups} jump={jump} />;
  }
}
