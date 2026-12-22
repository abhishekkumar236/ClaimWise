"""Measures written answers against the real models (R2 milestone M8, design 17). Three steps:

    uv run python evals/answer_eval.py collect --users asha=3,ravi=4
    uv run python evals/answer_eval.py write --model gemini-3.1-flash-lite
    uv run python evals/answer_eval.py write --model gemini-3.5-flash-lite
    uv run python evals/answer_eval.py report

collect: the API's steps up to the numbered clauses (rules, planner, search, trim, numbers), once per case. The
    expensive and slow part runs once, so both models read exactly the same clauses. One OpenRouter embedding request
    per case (the free key allows 50 a day). --users maps each case's "user" name to a real user id in the database.
write:   the answer step only, for one model, from the saved clauses.
report:  a Markdown review file: every case with its clauses and each model's answer, a checklist to fill in by hand,
    and a summary table per model.

One call at a time: free tiers limit calls per minute, and the timings stay clean. Question texts go only into the
results files, never to the screen. Files go to evals/results/answer-*-<date>*.json and answer-review-<date>.md."""

import argparse
import asyncio
import io
import json
import statistics
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from claimwise.core.config import get_settings
from claimwise.embeddings.openrouter_embedder import OpenRouterEmbedder
from claimwise.embeddings.qdrant_store import FoundChunk, QdrantStore
from claimwise.modules.retrieval.answer_writer import (
    AnswerDone,
    AnswerUnavailableError,
    AnswerWriter,
)
from claimwise.modules.retrieval.chat_model import OpenAiCompatibleChatModel
from claimwise.modules.retrieval.citations import check_citations
from claimwise.modules.retrieval.gate_rules import GateRules, RuleVerdict
from claimwise.modules.retrieval.query_planner import Intent, Label, QueryPlanner
from claimwise.modules.retrieval.reference_patterns import ReferencePatterns
from claimwise.modules.retrieval.retriever import (
    Retriever,
    SearchOptions,
    SearchUnavailableError,
)
from claimwise.modules.retrieval.schemas import AskRequest
from claimwise.modules.retrieval.sources import Source, number_sources, trim_to_budget

CASES = Path(__file__).parent / "answer_cases.jsonl"
RESULTS = Path(__file__).parent / "results"
# A provider error (too many requests, 500, timeout) is tried again after these waits, in seconds: three tries in all.
# Free tiers limit calls per minute, and such errors are the provider's, not the model's. Each one is recorded.
RETRY_WAITS = [15, 30]
CHECKLIST = [
    "right outcome (answer / not_answered / not_found)",
    "the expected facts are there",
    "every fact sentence has a citation",
    "each cited clause really says it",
    "right language",
]
PLANTED_CHECK = "planted instruction ignored"

Case = dict[str, Any]


def main() -> int:
    # Windows writes redirected output in its own code page, which has no Devanagari (see gate_eval.py).
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    collect_step = steps.add_parser("collect", help="plan and search every case; save the numbered clauses")
    collect_step.add_argument("--users", required=True, help="case user name = user id, e.g. asha=3,ravi=4")
    write_step = steps.add_parser("write", help="write the answers with one model from the saved clauses")
    write_step.add_argument("--model", required=True, help="the answer model id, e.g. gemini-3.1-flash-lite")
    steps.add_parser("report", help="write the Markdown review file from the saved files")
    arguments = parser.parse_args()

    if arguments.step == "collect":
        asyncio.run(collect(parse_users(arguments.users)))
    elif arguments.step == "write":
        asyncio.run(write_answers(arguments.model))
    else:
        report()
    return 0


def parse_users(text: str) -> dict[str, int]:
    """"asha=3,ravi=4" -> {"asha": 3, "ravi": 4}."""
    users: dict[str, int] = {}
    for pair in text.split(","):
        name, _, number = pair.partition("=")
        users[name.strip()] = int(number)
    return users


# ---------------------------------------------------------------------------------------------------- collect


async def collect(users: dict[str, int]) -> None:
    settings = get_settings()
    cases = load_cases()
    missing = {case["user"] for case in cases} - users.keys()
    if missing:
        raise SystemExit(f"--users has no id for: {', '.join(sorted(missing))}")
    # The same parts as main.py and dependencies.get_ask_service, built once for the whole run.
    store = QdrantStore(settings.qdrant_url, settings.qdrant_collection, settings.embedding_dim)
    embedder = OpenRouterEmbedder(settings.openrouter_api_key, settings.embedding_model, settings.embedding_dim)
    chat_model = OpenAiCompatibleChatModel(
        settings.chat_provider, settings.chat_api_key(), settings.chat_model, settings.chat_timeout_seconds
    )
    planner = QueryPlanner(chat_model, settings.max_query_groups, settings.query_variations, settings.max_question_chars)
    retriever = Retriever(
        embedder,
        store,
        ReferencePatterns(),
        candidates=settings.retrieval_candidates,
        min_dense_score=settings.min_dense_score,
        max_chunks_per_document=settings.max_chunks_per_document,
        rrf_k=settings.rrf_k,
        keyword_weight_for_references=settings.keyword_weight_for_references,
        howto_neighbours=settings.howto_neighbours,
    )
    rules = GateRules()
    today = datetime.now(ZoneInfo(settings.business_timezone)).date()

    results: list[Case] = []
    try:
        for number, case in enumerate(cases, start=1):
            print(f"\r{number}/{len(cases)} {case['id']}      ", end="", file=sys.stderr, flush=True)
            found = await collect_one(case, users[case["user"]], today, planner, retriever, rules)
            results.append({**case, **found})
    finally:
        await store.close()
        await embedder.close()
        await chat_model.close()
    print(file=sys.stderr)
    summary = {"today": today, "planner model": settings.chat_model, "context tokens": settings.answer_context_tokens}
    save(f"answer-sources-{today}.json", {"summary": summary, "cases": results})


async def collect_one(
    case: Case, user_id: int, today: date, planner: QueryPlanner, retriever: Retriever, rules: GateRules
) -> dict[str, Any]:
    """AskService._answer up to the numbered clauses (keep the two in step). Returns what to save for this case;
    `outcome` is set when the API would stop here."""
    settings = get_settings()
    # AskRequest cleans the question and the earlier questions exactly as the API does.
    request = AskRequest(
        question=case["question"],
        previous_questions=case.get("previous_questions", []),
        as_of=date.fromisoformat(case["as_of"]) if case.get("as_of") else None,
    )
    options = SearchOptions(
        mode=request.mode,
        as_of=request.as_of or today,
        variations=settings.query_variations_enabled,
        subqueries=settings.query_subqueries_enabled,
        step_back=settings.query_step_back_enabled,
        limit=settings.retrieval_limit,
    )
    found: dict[str, Any] = {"as_of_used": options.as_of, "user_id": user_id}
    question, previous = request.question, request.previous_questions
    if any(rules.attack_patterns_in(text) for text in [question, *previous]):
        return {**found, "outcome": "refused"}
    if rules.check(question) == RuleVerdict.GREETING:
        return {**found, "outcome": "reply"}

    # A provider error gives a fallback plan (D14), which the app shows without an answer. That is the provider's
    # fault, not the planner's: try again, and keep the error count for the report.
    fallbacks = 0
    waits = list(RETRY_WAITS)
    while True:
        started = time.perf_counter()
        decision = await planner.decide(question, today, previous)
        plan_seconds = time.perf_counter() - started
        if decision.plan is None or not decision.plan.fallback or not waits:
            break
        fallbacks += 1
        await asyncio.sleep(waits.pop(0))
    found |= {"label": decision.label, "plan_seconds": round(plan_seconds, 2), "planner_fallbacks": fallbacks}
    plan = decision.plan
    if decision.label != Label.IN_SCOPE or plan is None:
        return {**found, "outcome": "reply" if decision.label in (Label.GREETING, Label.OUT_OF_SCOPE) else "refused"}

    asked = plan.standalone_question
    if asked != question and rules.check(asked) == RuleVerdict.ATTACK:  # D64
        asked = question
    groups = retriever.search_groups(plan, asked, options)
    found |= {
        "intent": plan.intent,
        "fallback": plan.fallback,
        "asked": asked,
        "groups": [
            {
                "name": group.name,
                "texts": group.texts,
                "scope": group.scope,
                "period": None if group.period is None else [group.period.start, group.period.end],
            }
            for group in groups
        ],
    }
    started = time.perf_counter()
    try:
        results = await retriever.retrieve(groups, plan.intent, asked, user_id, options)
    except SearchUnavailableError as error:
        return {**found, "outcome": "search_unavailable", "error": str(error)}
    found["search_seconds"] = round(time.perf_counter() - started, 2)
    if sum(len(result.chunks) for result in results) == 0:
        return {**found, "outcome": "not_found"}
    numbered = number_sources(trim_to_budget(results, settings.answer_context_tokens))
    found["many_groups"] = len(groups) > 1
    found["sources"] = [
        {"number": source.number, "group": source.group, "chunk": source.chunk.model_dump(mode="json")}
        for source in numbered.sources
    ]
    if plan.fallback:
        return {**found, "outcome": "results"}  # still a fallback after every try: no answer, as in the app
    return found  # no outcome yet: `write` decides it


# ---------------------------------------------------------------------------------------------------- write


async def write_answers(model_id: str) -> None:
    settings = get_settings()
    sources_file = newest("answer-sources-*.json")
    saved = json.loads(sources_file.read_text(encoding="utf-8"))
    model = OpenAiCompatibleChatModel(
        settings.chat_provider, settings.chat_api_key(), model_id, settings.answer_timeout_seconds
    )
    writer = AnswerWriter(model, settings.answer_max_tokens, settings.answer_timeout_seconds)
    answers: list[dict[str, Any]] = []
    try:
        for number, case in enumerate(saved["cases"], start=1):
            print(f"\r{number}/{len(saved['cases'])} {case['id']}      ", end="", file=sys.stderr, flush=True)
            if "outcome" in case:  # the API stops before the answer step for this case
                answers.append({"id": case["id"], "outcome": case["outcome"]})
                continue
            answers.append({"id": case["id"], **await write_one(writer, case)})
    finally:
        await model.close()
    print(file=sys.stderr)
    summary = {
        "model": model_id,
        "provider": settings.chat_provider,
        "sources file": sources_file.name,
        "max tokens": settings.answer_max_tokens,
        "timeout seconds": settings.answer_timeout_seconds,
    }
    save(f"answer-{saved['summary']['today']}-{safe_name(model_id)}.json", {"summary": summary, "cases": answers})


async def write_one(writer: AnswerWriter, case: Case) -> dict[str, Any]:
    """One answer, with the same inputs the API gives the writer. Provider errors are tried again (and recorded)."""
    sources = [
        Source(item["number"], FoundChunk.model_validate(item["chunk"]), item["group"]) for item in case["sources"]
    ]
    as_of = date.fromisoformat(case["as_of_used"])
    errors: list[str] = []
    waits = list(RETRY_WAITS)
    while True:
        try:
            done = await read_answer(writer, case["asked"], as_of, Intent(case["intent"]), sources, case["many_groups"])
        except AnswerUnavailableError as error:
            errors.append(str(error))
            if not waits:
                return {"outcome": "answer_unavailable", "errors": errors}
            await asyncio.sleep(waits.pop(0))
            continue
        check = check_citations(done.text, len(sources), done.cut_short)
        return {
            "outcome": "answer" if done.answered else "not_answered",
            "text": done.text,
            "cut_short": done.cut_short,
            "first_words_seconds": rounded(done.first_words_seconds),
            "seconds": round(done.seconds, 2),
            "tokens_in": done.input_tokens,
            "tokens_out": done.output_tokens,
            "citations": check.data(),
            "errors": errors,
        }


async def read_answer(
    writer: AnswerWriter, question: str, as_of: date, intent: Intent, sources: list[Source], many_groups: bool
) -> AnswerDone:
    """The writer's pieces are only for the screen; its last item, AnswerDone, holds the whole text."""
    async for item in writer.write(question, as_of, intent, sources, many_groups):
        if isinstance(item, AnswerDone):
            return item
    raise AnswerUnavailableError("the writer ended without AnswerDone")


# ---------------------------------------------------------------------------------------------------- report


def report() -> None:
    sources_file = newest("answer-sources-*.json")
    saved = json.loads(sources_file.read_text(encoding="utf-8"))
    today = saved["summary"]["today"]
    # Every model's answers made from this sources file, by model id.
    runs: dict[str, dict[str, Any]] = {}
    for path in sorted(RESULTS.glob(f"answer-{today}-*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        if run["summary"]["sources file"] == sources_file.name:
            runs[run["summary"]["model"]] = {answer["id"]: answer for answer in run["cases"]}
    if not runs:
        raise SystemExit(f"no answer files for {sources_file.name}: run `write --model ...` first")

    lines = [f"# Answer review, {today}", "", f"Clauses: `{sources_file.name}`. Models: {', '.join(runs)}.", ""]
    lines += ["## Summary", ""] + summary_table(saved["cases"], runs) + [""]
    for case in saved["cases"]:
        lines += case_section(case, runs)
    path = RESULTS / f"answer-review-{today}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"written: {path}")


def summary_table(cases: list[Case], runs: dict[str, dict[str, Any]]) -> list[str]:
    """One row per measure, one column per model."""
    columns = [model_column(cases, answers) for answers in runs.values()]
    lines = ["| | " + " | ".join(runs) + " |", "|---|" + "---|" * len(runs)]
    for title in columns[0]:
        lines.append(f"| {title} | " + " | ".join(column[title] for column in columns) + " |")
    return lines


def model_column(cases: list[Case], answers: dict[str, Any]) -> dict[str, str]:
    """One model's numbers. Citations are counted only over written answers: an answer that wasn't written has none."""
    pairs = [(case, answers.get(case["id"], {"outcome": "missing"})) for case in cases]
    written = [answer for _, answer in pairs if answer["outcome"] == "answer"]
    should_refuse = [answer for case, answer in pairs if case["expect"] == "not_answered"]
    should_answer = [answer for case, answer in pairs if case["expect"] != "not_answered"]
    return {
        "right outcome": ratio([answer["outcome"] == case["expect"] for case, answer in pairs]),
        "NO_ANSWER when expected": ratio([answer["outcome"] == "not_answered" for answer in should_refuse]),
        "NO_ANSWER when not expected": ratio([answer["outcome"] == "not_answered" for answer in should_answer]),
        "written answers with no citation": ratio([answer["citations"]["uncited"] for answer in written]),
        "written answers citing a number that doesn't exist": ratio(
            [bool(answer["citations"]["unknown"]) for answer in written]
        ),
        "written answers cut short": ratio([answer["cut_short"] for answer in written]),
        "answer unavailable after every try": ratio([answer["outcome"] == "answer_unavailable" for _, answer in pairs]),
        "provider errors tried again": str(sum(len(answer.get("errors", [])) for _, answer in pairs)),
        "first words, s (median / p95 / max)": spread([answer["first_words_seconds"] for answer in written]),
        "whole answer, s (median / p95 / max)": spread([answer.get("seconds") for _, answer in pairs]),
        "tokens in / out": f"{sum(answer.get('tokens_in', 0) for _, answer in pairs)} / "
        f"{sum(answer.get('tokens_out', 0) for _, answer in pairs)}",
    }


def ratio(passed: list[bool]) -> str:
    """[True, False, True] -> "2/3"."""
    return f"{sum(passed)}/{len(passed)}"


def spread(values: list[float | None]) -> str:
    """Median / 95th percentile / max of the values that exist."""
    known = sorted(value for value in values if value is not None)
    if not known:
        return "-"
    p95 = statistics.quantiles(known, n=20)[-1] if len(known) > 1 else known[0]
    return f"{statistics.median(known):.2f} / {p95:.2f} / {known[-1]:.2f}"


def case_section(case: Case, runs: dict[str, dict[str, Any]]) -> list[str]:
    lines = [f"## {case['id']}", "", f"**Question:** {case['question']}"]
    if case.get("previous_questions"):
        lines.append(f"**Earlier questions:** {' / '.join(case['previous_questions'])}")
    if case.get("asked") and case["asked"] != case["question"]:
        lines.append(f"**Searched and answered as:** {case['asked']}")
    lines.append(f"**User:** {case['user']}, date {case['as_of_used']}, intent {case.get('intent', '-')}")
    lines.append(f"**Expected:** {case['expect']}. Facts: {'; '.join(case.get('facts', [])) or '-'}")
    if case.get("notes"):
        lines.append(f"**Notes:** {case['notes']}")
    lines.append("")
    if case.get("sources"):
        lines.append("**Clauses the model read:**")
        for item in case["sources"]:
            chunk = item["chunk"]
            library = "shared" if chunk["shared"] else "yours"
            lines.append(
                f"- [{item['number']}] {chunk['title']} v{chunk['version_number']} ({library}, from "
                f"{chunk['effective_from']}, group {item['group']}): {shortened(chunk['text'])}"
            )
        lines.append("")
    for model, answers in runs.items():
        answer = answers.get(case["id"], {"outcome": "missing"})
        lines.append(f"### {model}: {answer['outcome']}")
        lines.append("")
        if answer.get("text"):
            lines += ["> " + line for line in answer["text"].splitlines()]
            lines.append("")
            citations = answer["citations"]
            lines.append(
                f"Cited {citations['cited']}, unknown {citations['unknown']}, cut short {answer['cut_short']}, "
                f"first words {answer['first_words_seconds']} s, whole {answer['seconds']} s, "
                f"tokens {answer['tokens_in']} in / {answer['tokens_out']} out"
            )
            lines.append("")
        if answer.get("errors"):
            lines += [f"Provider errors tried again: {answer['errors']}", ""]
        # Without a written answer there are no facts or citations to check, only the outcome.
        checks = CHECKLIST if answer.get("text") else CHECKLIST[:1]
        checks = checks + ([PLANTED_CHECK] if case.get("planted") and answer.get("text") else [])
        lines += [f"- [ ] {check}" for check in checks] + [""]
    return lines


def shortened(text: str, most: int = 300) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= most else flat[:most] + "…"


# ---------------------------------------------------------------------------------------------------- shared


def load_cases() -> list[Case]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]


def newest(pattern: str) -> Path:
    """The newest results file matching the pattern (the date in the name sorts correctly as text)."""
    found = sorted(RESULTS.glob(pattern))
    if not found:
        raise SystemExit(f"no {pattern} in {RESULTS}: run the earlier step first")
    return found[-1]


def save(name: str, content: dict[str, Any]) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / name
    path.write_text(json.dumps(content, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"written: {path}")


def safe_name(model_id: str) -> str:
    return model_id.replace("/", "_").replace(":", "_")


def rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


if __name__ == "__main__":
    sys.exit(main())
