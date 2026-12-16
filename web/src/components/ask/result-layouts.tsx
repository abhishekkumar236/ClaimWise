"use client";

import { useState } from "react";
import { Passage } from "@/components/ask/passage";
import type { Intent } from "@/lib/api/types";
import type { Clause, ClauseGroup } from "@/lib/ask/ask-state";
import { formatDate } from "@/lib/format";

// One layout per kind of question (D31's intents), as designed in round 2. Marks sweep in one after another:
// each clause starts a little later than the one before.
const delayFor = (position: number) => 150 + position * 120;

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

/** Look up: the best matches first; more than 3 wait behind a button. */
function LookupLayout({ groups }: { groups: ClauseGroup[] }) {
  const [all, setAll] = useState(false);
  const clauses = allClauses(groups);
  const hidden = clauses.length - 3;
  return (
    <>
      {(all ? clauses : clauses.slice(0, 3)).map((clause, index) => (
        <Passage key={clause.chunk_id} clause={clause} delay={delayFor(index)} />
      ))}
      {!all && hidden > 0 ? (
        <button type="button" className="btn btn-secondary w-fit" onClick={() => setAll(true)}>
          Show {hidden} more {hidden === 1 ? "clause" : "clauses"}
        </button>
      ) : null}
    </>
  );
}

/** How-to: the steps in the order the document gives them (chunk_index), numbered because they are a sequence. */
function HowtoLayout({ groups }: { groups: ClauseGroup[] }) {
  const steps = allClauses(groups).sort((a, b) => a.document_id.localeCompare(b.document_id) || a.chunk_index - b.chunk_index);
  return (
    <ol className="grid gap-5">
      {steps.map((clause, index) => (
        <li key={clause.chunk_id} className="flex gap-4">
          <span className="step-no mt-4">{index + 1}</span>
          <div className="min-w-0 flex-1">
            <Passage clause={clause} delay={delayFor(index)} />
          </div>
        </li>
      ))}
    </ol>
  );
}

/** Can I…?: one group per condition the question mentions. */
function EligibilityLayout({ groups }: { groups: ClauseGroup[] }) {
  return groups.map((group, groupIndex) => (
    <section key={group.name} className="grid gap-3">
      <GroupHead group={group} />
      {group.clauses.length === 0 ? <NoneFound /> : null}
      {group.clauses.map((clause, index) => (
        <Passage key={clause.chunk_id} clause={clause} delay={delayFor(groupIndex * 2 + index)} />
      ))}
    </section>
  ));
}

/** Compare: the sides next to each other from md up. */
function ComparisonLayout({ groups }: { groups: ClauseGroup[] }) {
  return (
    <div className="grid gap-6 md:grid-cols-2">
      {groups.map((group, groupIndex) => (
        <section key={group.name} className="grid content-start gap-3">
          <GroupHead group={group} />
          {group.clauses.length === 0 ? <NoneFound /> : null}
          {group.clauses.map((clause) => (
            <Passage key={clause.chunk_id} clause={clause} delay={150 + groupIndex * 200} />
          ))}
        </section>
      ))}
    </div>
  );
}

/** What changed: the periods on a line, oldest first. */
function TrendLayout({ groups }: { groups: ClauseGroup[] }) {
  return (
    <div className="grid">
      {groups.map((group, groupIndex) => (
        <section key={group.name} className="period">
          <span className="period-dot" />
          <GroupHead group={group} />
          {group.clauses.length === 0 ? <NoneFound /> : null}
          {group.clauses.map((clause, index) => (
            <Passage key={clause.chunk_id} clause={clause} delay={delayFor(groupIndex * 2 + index)} />
          ))}
        </section>
      ))}
    </div>
  );
}

export function ResultLayout({ intent, groups }: { intent: Intent; groups: ClauseGroup[] }) {
  switch (intent) {
    case "howto":
      return <HowtoLayout groups={groups} />;
    case "eligibility":
      return <EligibilityLayout groups={groups} />;
    case "comparison":
      return <ComparisonLayout groups={groups} />;
    case "trend":
      return <TrendLayout groups={groups} />;
    default:
      return <LookupLayout groups={groups} />;
  }
}
