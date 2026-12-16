"use client";

import { Columns2, Info, ListChecks, ListOrdered, TextSearch, TrendingUp, type LucideIcon } from "lucide-react";
import { useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { useMediaQuery } from "@/hooks/use-media-query";

// "Different questions, laid out differently": ARIA tabs. Click or arrow keys (both directions, since the list is a
// row on small screens and a column from 64rem), Home and End. Choosing a tab replays its highlighter marks.

interface QuestionType {
  id: string;
  name: string;
  description: string;
  icon: LucideIcon;
  panel: ReactNode;
}

const Mark = ({ children, delay }: { children: ReactNode; delay?: number }) => (
  <mark className="marker-sweep" style={delay ? ({ "--delay": `${delay}ms` } as CSSProperties) : undefined}>
    {children}
  </mark>
);

const FHP = "Family Health Plan, policy wording";

const TYPES: QuestionType[] = [
  {
    id: "lookup",
    name: "Look up a rule",
    description: "One clause that answers it",
    icon: TextSearch,
    panel: (
      <>
        <p className="question">What counts as a pre-existing disease?</p>
        <article className="passage">
          <div className="passage-head">
            <span className="passage-title">{FHP}</span>
            <span className="badge badge-neutral">Version 2</span>
            <span className="passage-meta">In force from 1 April 2024</span>
          </div>
          <p className="passage-quote">
            2.14 <Mark>Pre-existing disease means</Mark> any condition, ailment, injury or disease that was diagnosed by a
            physician, or for which medical advice or treatment was received, within 36 months before the first policy
            start date.
          </p>
        </article>
      </>
    ),
  },
  {
    id: "howto",
    name: "How to do something",
    description: "The steps, in document order",
    icon: ListOrdered,
    panel: (
      <>
        <p className="question">How do I make a cashless claim?</p>
        <article className="passage">
          <div className="passage-head">
            <span className="passage-title">{FHP}</span>
            <span className="passage-meta">Clause 7.2</span>
          </div>
          <p className="passage-quote">
            For a planned admission, tell the claims team at least <Mark>48 hours before you are admitted</Mark>. For an
            emergency, tell them within 24 hours of admission.
          </p>
        </article>
        <article className="passage">
          <div className="passage-head">
            <span className="passage-title">{FHP}</span>
            <span className="passage-meta">Clause 7.3</span>
          </div>
          <p className="passage-quote">
            Show your health card and a photo ID at the insurance desk of a <Mark delay={650}>network hospital</Mark>.
            The hospital sends the pre-authorisation request on your behalf.
          </p>
        </article>
      </>
    ),
  },
  {
    id: "elig",
    name: "Can I…?",
    description: "One group per condition you mention",
    icon: ListChecks,
    panel: (
      <>
        <p className="question">I&apos;m 62 and have diabetes. Can I buy this plan?</p>
        <div className="grid gap-2">
          <h3 className="group-title">Entry age</h3>
          <article className="passage">
            <p className="passage-quote">
              2.3 Adults aged <Mark>18 to 65 years</Mark> can buy this plan. Children can be covered from 91 days old
              under a family floater.
            </p>
          </article>
        </div>
        <div className="grid gap-2">
          <h3 className="group-title">Existing conditions</h3>
          <article className="passage">
            <p className="passage-quote">
              4.3 Treatment of a pre-existing disease is not covered until{" "}
              <Mark delay={650}>36 months of continuous coverage</Mark> have passed, provided the disease was declared in
              the proposal form.
            </p>
          </article>
        </div>
      </>
    ),
  },
  {
    id: "compare",
    name: "Compare",
    description: "Both sides, next to each other",
    icon: Columns2,
    panel: (
      <>
        <p className="question">Room rent: version 1 against version 2</p>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="grid content-start gap-2">
            <h3 className="group-title">
              Version 1<span className="block font-normal text-faint">1 April 2021 to 31 March 2024</span>
            </h3>
            <article className="passage">
              <p className="passage-quote">
                3.2 Room rent is covered up to <Mark>1% of the sum insured per day</Mark>. Other charges are reduced in
                the same proportion if a more expensive room is chosen.
              </p>
            </article>
          </div>
          <div className="grid content-start gap-2">
            <h3 className="group-title">
              Version 2<span className="block font-normal text-faint">From 1 April 2024</span>
            </h3>
            <article className="passage">
              <p className="passage-quote">
                3.2 Room rent is covered for a single private room with air conditioning. There is{" "}
                <Mark delay={650}>no daily limit</Mark>.
              </p>
            </article>
          </div>
        </div>
      </>
    ),
  },
  {
    id: "trend",
    name: "What changed",
    description: "Each version, oldest first",
    icon: TrendingUp,
    panel: (
      <>
        <p className="question">How has the free-look period changed?</p>
        <div className="grid gap-3" aria-label="Free-look period by version">
          <div className="trend-row">
            <span className="trend-label">
              Version 1<span>2021 to 2024</span>
            </span>
            <span className="trend-track">
              <span className="trend-bar" style={{ width: "50%" }} />
            </span>
            <span className="trend-value">15 days</span>
          </div>
          <div className="trend-row">
            <span className="trend-label">
              Version 2<span>2024 onwards</span>
            </span>
            <span className="trend-track">
              <span className="trend-bar" style={{ width: "100%" }} />
            </span>
            <span className="trend-value">30 days</span>
          </div>
        </div>
        <article className="passage">
          <div className="passage-head">
            <span className="passage-title">Version 2, clause 5.1</span>
            <span className="passage-meta">In force from 1 April 2024</span>
          </div>
          <p className="passage-quote">
            You have <Mark>30 days from the date you receive the policy document</Mark> to review its terms and return
            it if you are not satisfied.
          </p>
        </article>
      </>
    ),
  },
];

export function QuestionTypes() {
  const [selected, setSelected] = useState("lookup");
  // The list is a column from 64rem up, a row that scrolls sideways below; screen readers are told which
  const vertical = useMediaQuery("(min-width: 64rem)");
  const tabs = useRef<Array<HTMLButtonElement | null>>([]);

  const select = (index: number, focus: boolean) => {
    const type = TYPES[index];
    if (!type) return;
    setSelected(type.id);
    const tab = tabs.current[index];
    if (focus) tab?.focus();
    tab?.scrollIntoView({ block: "nearest", inline: "nearest" });
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = TYPES.findIndex((type) => type.id === selected);
    const last = TYPES.length - 1;
    const to = {
      ArrowDown: index + 1,
      ArrowRight: index + 1,
      ArrowUp: index - 1,
      ArrowLeft: index - 1,
      Home: 0,
      End: last,
    }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    select((to + TYPES.length) % TYPES.length, true);
  };

  return (
    <div className="wrap grid grid-cols-1 gap-10 lg:grid-cols-[21rem_minmax(0,1fr)] lg:gap-14">
      <div>
        <h2 className="text-3xl md:text-4xl">Different questions, laid out differently</h2>
        <p className="mt-4 text-lg text-muted">
          ClaimWise works out what kind of question you asked and arranges the clauses to fit it.
        </p>
        <div
          role="tablist"
          aria-label="Question types"
          aria-orientation={vertical ? "vertical" : "horizontal"}
          className="qtypes mt-8"
          onKeyDown={onKeyDown}
        >
          {TYPES.map((type, index) => {
            const Icon = type.icon;
            const on = type.id === selected;
            return (
              <button
                key={type.id}
                ref={(node) => {
                  tabs.current[index] = node;
                }}
                type="button"
                role="tab"
                id={`t-${type.id}`}
                aria-controls={`p-${type.id}`}
                aria-selected={on}
                tabIndex={on ? 0 : -1}
                className="qtype"
                onClick={() => select(index, false)}
              >
                <Icon className="icon size-5" aria-hidden="true" />
                <span>
                  <span className="qtype-name">{type.name}</span>
                  <span className="qtype-desc">{type.description}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* The panel matches the tab list's height on large screens (no jump between tabs); the note sits at the bottom */}
      <div className="panel flex min-w-0 flex-col p-5 md:p-7">
        <div className="mb-6">
          {/* Hidden panels have no box; when one is shown again its marks' animation starts over by itself */}
          {TYPES.map((type) => (
            <div
              key={type.id}
              role="tabpanel"
              id={`p-${type.id}`}
              aria-labelledby={`t-${type.id}`}
              className="grid gap-5"
              hidden={type.id !== selected}
            >
              {type.panel}
            </div>
          ))}
        </div>
        <p className="mt-auto flex items-start gap-2.5 border-t border-line pt-5 text-sm text-muted">
          <Info className="icon mt-0.5 size-4 shrink-0 text-faint" aria-hidden="true" />
          Today ClaimWise shows the matching clauses. Written answers that cite them are coming. Examples use a sample
          policy.
        </p>
      </div>
    </div>
  );
}
