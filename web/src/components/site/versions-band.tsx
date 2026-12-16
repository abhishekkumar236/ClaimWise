"use client";

import { useState } from "react";
import { useToday } from "@/hooks/use-today";
import { appliesOn, formatDate, inForce } from "@/lib/format";

// "Rules change. ClaimWise keeps every version." Choose a date and see which version of a sample clause applied.
// Sample data: the app itself asks the API with the question's "Rules in force on" date.

const VERSIONS = [
  { id: "1", label: "Version 1", from: "2021-04-01", to: "2024-04-01", months: 48 }, // `to` as the API sends it
  { id: "2", label: "Version 2", from: "2024-04-01", to: null, months: 36 },
] as const;
const CHOICES = ["2023-03-01", "2024-03-31", "2024-04-01", "today"] as const;
const RANGE_START = Date.UTC(2021, 0, 1);
const RANGE_END = Date.UTC(2027, 0, 1);

export function VersionsBand() {
  const today = useToday();
  const [choice, setChoice] = useState<(typeof CHOICES)[number]>("today");
  const day = choice === "today" ? today : choice; // null only for "today" before the browser knows the date
  const version = (day && VERSIONS.find((v) => appliesOn(day, v.from, v.to))) || VERSIONS[1];
  const share = day ? Math.min(1, Math.max(0, (Date.parse(`${day}T00:00:00Z`) - RANGE_START) / (RANGE_END - RANGE_START))) : null;

  return (
    <div className="grid content-start gap-6">
      <div>
        <p id="asof-label" className="text-sm font-medium">
          Show the rule on
        </p>
        {/* toggle buttons, not role="radio": a radio group promises arrow-key moves this doesn't have */}
        <div className="mt-3 flex flex-wrap gap-2" role="group" aria-labelledby="asof-label">
          {CHOICES.map((value) => (
            <button
              key={value}
              type="button"
              className="asof"
              aria-pressed={choice === value}
              onClick={() => setChoice(value)}
            >
              {value === "today" ? "Today" : formatDate(value)}
            </button>
          ))}
        </div>
      </div>

      <div className="timeline" aria-hidden="true">
        <div className="timeline-track">
          {VERSIONS.map((v) => (
            <span
              key={v.id}
              className="timeline-seg"
              data-version={v.id}
              data-active={v.id === version.id ? "" : undefined}
              style={v.id === "1" ? { left: "5%", width: "50%" } : { left: "55%", width: "45%" }}
            >
              <span>{v.label}</span>
            </span>
          ))}
          {share === null ? null : <span className="timeline-pin" style={{ left: `${(share * 100).toFixed(2)}%` }} />}
        </div>
        <div className="timeline-years">
          {[2021, 2022, 2023, 2024, 2025, 2026].map((year) => (
            <span key={year}>{year}</span>
          ))}
        </div>
      </div>

      <article className="passage" aria-live="polite">
        <div className="passage-head">
          <span className="passage-title">Family Health Plan, clause 4.3</span>
          <span className="badge badge-neutral">{version.label}</span>
          <span className="passage-meta">{inForce(version.from, version.to)}</span>
        </div>
        <p className="passage-quote">
          Treatment of a pre-existing disease is{" "}
          {/* A new key for each choice: the mark is drawn again, so the highlighter sweeps in again */}
          <mark key={`${choice}-${version.id}`} className="marker-sweep">
            not covered until {version.months} months
          </mark>{" "}
          of continuous coverage have passed since the first policy start date.
        </p>
        <p className="passage-foot">
          {/* one span: the foot is a flex row, and its gap would split the sentence ("2026 . Sample") */}
          <span>
            Applies on{" "}
            <span className="tabular-nums">
              {choice === "today" ? (today ? `today, ${formatDate(today)}` : "today") : formatDate(choice)}
            </span>
            . Sample policy.
          </span>
        </p>
      </article>
    </div>
  );
}
