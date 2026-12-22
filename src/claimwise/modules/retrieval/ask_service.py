"""One question, start to end, as a stream of events (design 7, D34; R2 design 3): cache, rules, the model (label +
plan), search, numbered results, then the written answer and its citations. Every stream ends with exactly one `done`
event, also after a failure."""

import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from fastapi.sse import ServerSentEvent

from claimwise.modules.limits.strike_tracker import StrikeTracker
from claimwise.modules.retrieval import replies
from claimwise.modules.retrieval.answer_writer import (
    AnswerDone,
    AnswerPiece,
    AnswerUnavailableError,
    AnswerWriter,
)
from claimwise.modules.retrieval.ask_cache import AskCache, StoredEvent
from claimwise.modules.retrieval.citations import CitationCheck, check_citations
from claimwise.modules.retrieval.gate_rules import GateRules, RuleVerdict
from claimwise.modules.retrieval.query_planner import (
    Label,
    Period,
    QueryPlan,
    QueryPlanner,
)
from claimwise.modules.retrieval.retriever import (
    ResultChunk,
    Retriever,
    SearchGroup,
    SearchOptions,
    SearchUnavailableError,
)
from claimwise.modules.retrieval.schemas import AskRequest
from claimwise.modules.retrieval.sources import (
    NumberedResults,
    number_sources,
    trim_to_budget,
)

logger = logging.getLogger(__name__)

_REPLIES = {
    Label.GREETING: ("greeting", replies.GREETING),
    Label.OUT_OF_SCOPE: ("out_of_scope", replies.OUT_OF_SCOPE),
}
_ATTACKS = {Label.PROMPT_INJECTION, Label.HARMFUL}
# Refusals are not cached (each one must add a strike), nor errors (asking again should try again).
_CACHED_OUTCOMES = {"answer", "results", "not_found", "reply"}


@dataclass(frozen=True)
class AskSwitches:
    """The server's switches (config). A request can turn a part off, never on."""

    variations: bool
    subqueries: bool
    step_back: bool
    limit: int  # chunks per answer when the request names none
    answer: bool  # answer_enabled: write answers (R2)
    context_tokens: int  # answer_context_tokens: size budget for the clauses the model reads (R2 design 4)


class AskService:
    def __init__(
        self,
        rules: GateRules,
        planner: QueryPlanner,
        retriever: Retriever,
        strikes: StrikeTracker,
        cache: AskCache,
        switches: AskSwitches,
        writer: AnswerWriter,
    ) -> None:
        self._rules = rules
        self._planner = planner
        self._retriever = retriever
        self._writer = writer
        self._strikes = strikes
        self._cache = cache
        self._switches = switches

    async def ask(self, user_id: int, request: AskRequest, today: date) -> AsyncIterator[ServerSentEvent]:
        """The question is already cleaned (AskRequest). `today`: the date in India, from the server's clock."""
        options = SearchOptions(
            mode=request.mode,
            as_of=request.as_of or today,
            variations=request.variations and self._switches.variations,
            subqueries=request.subqueries and self._switches.subqueries,
            step_back=request.step_back and self._switches.step_back,
            limit=request.limit or self._switches.limit,
        )
        answer = request.answer and self._switches.answer
        key = self._cache.key(
            user_id,
            {
                "question": request.question,
                "previous_questions": request.previous_questions,
                "answer": answer,
                **asdict(options),
            },
        )
        cached = await self._cache.get(key)
        if cached is not None:
            logger.info("ask: user %d, answered from the cache", user_id)
            for event in cached:
                yield _sse(event)
            return

        events: list[StoredEvent] = []
        try:
            # aclosing: when the browser leaves, FastAPI closes this generator; the close must reach the answer
            # writer at once, so it stops the model (R2 design 6.4). Python doesn't close nested generators itself.
            async with aclosing(self._answer(user_id, request, options, answer, today)) as stream:
                async for event in stream:
                    events.append(event)
                    yield _sse(event)
        except Exception:
            # A bug, not a known failure: the stream still ends properly, and the log has the details.
            logger.exception("ask: user %d, failed", user_id)
            yield _sse(_error("internal_error", replies.INTERNAL_ERROR))
            yield _sse(_done("error"))
            return
        if (
            events[-1].data["outcome"] in _CACHED_OUTCOMES
            and not _used_fallback(events)
            and not any(event.event == "error" for event in events)
        ):
            await self._cache.put(key, _joined(events))

    async def _answer(
        self, user_id: int, request: AskRequest, options: SearchOptions, answer: bool, today: date
    ) -> AsyncGenerator[StoredEvent]:
        question, previous = request.question, request.previous_questions
        # A known attack in an earlier question is refused like one in the question (R2 design 8.2); only the
        # question itself can be a greeting.
        attacks = [name for text in [question, *previous] for name in self._rules.attack_patterns_in(text)]
        if attacks:
            await self._refuse(user_id, "rule " + ", ".join(dict.fromkeys(attacks)))
            yield _message("refused", replies.REFUSED)
            yield _done("refused")
            return
        if self._rules.check(question) == RuleVerdict.GREETING:
            yield _message("greeting", replies.GREETING)
            yield _done("reply")
            return

        yield StoredEvent(event="stage", data={"stage": "planning"})
        started = time.perf_counter()
        decision = await self._planner.decide(question, today, previous)
        plan_seconds = time.perf_counter() - started
        if decision.label in _REPLIES:
            kind, text = _REPLIES[decision.label]
            yield _message(kind, text)
            yield _done("reply")
            return
        if decision.label in _ATTACKS:
            await self._refuse(user_id, f"model {decision.label}")
            yield _message("refused", replies.REFUSED)
            yield _done("refused")
            return
        plan = decision.plan
        if plan is None:  # the planner gives every in_scope decision a plan; this keeps the type checker sure
            raise RuntimeError("an in_scope decision without a plan")

        # The stand-alone question (D60) is searched and answered. It is model output, so it passes the rules too: a
        # rewrite that hits one is replaced by the typed question (D64).
        asked = plan.standalone_question
        if asked != question and self._rules.check(asked) == RuleVerdict.ATTACK:
            logger.warning("ask: user %d, the rewritten question hit a rule; the typed question is used", user_id)
            asked = question

        groups = self._retriever.search_groups(plan, asked, options)
        yield StoredEvent(event="plan", data=_plan_data(plan, groups))
        yield StoredEvent(event="stage", data={"stage": "searching"})
        started = time.perf_counter()
        try:
            results = await self._retriever.retrieve(groups, plan.intent, asked, user_id, options)
        except SearchUnavailableError as error:
            logger.error("ask: user %d, search unavailable: %s", user_id, error)
            yield _error("search_unavailable", replies.SEARCH_UNAVAILABLE)
            yield _done("error")
            return
        found = sum(len(result.chunks) for result in results)
        # Times per step for M5's measurements; never the question (it may hold personal details).
        logger.info(
            "ask: user %d, intent %s, fallback %s, %d groups, %d chunks, plan %.2f s, search %.2f s",
            user_id, plan.intent, plan.fallback, len(groups), found, plan_seconds, time.perf_counter() - started,
        )
        if found == 0:
            yield _message("not_found", replies.NOT_FOUND)
            yield _done("not_found")
            return
        # Numbered and trimmed before the results event, so the screen shows exactly what the model reads.
        numbered = number_sources(trim_to_budget(results, self._switches.context_tokens))
        yield StoredEvent(event="results", data=_results_data(numbered))
        if not answer or plan.fallback:  # D14: no answer from a question the model couldn't check
            yield _done("results")
            return

        yield StoredEvent(event="stage", data={"stage": "writing"})
        written: AnswerDone | None = None
        try:
            pieces = self._writer.write(asked, options.as_of, plan.intent, numbered.sources, many_groups=len(groups) > 1)
            async with aclosing(pieces):
                async for item in pieces:
                    if isinstance(item, AnswerPiece):
                        yield StoredEvent(event="answer", data={"text": item.text})
                    else:
                        written = item
        except AnswerUnavailableError as error:
            logger.warning("ask: user %d, answer unavailable: %s", user_id, error)
            yield _error("answer_unavailable", replies.ANSWER_UNAVAILABLE)
            yield _done("results")
            return
        if written is None:  # the writer always ends with AnswerDone; this keeps the type checker sure
            raise RuntimeError("the answer writer ended without AnswerDone")
        if not written.answered:
            _log_answer(user_id, written, None, len(numbered.sources))
            yield _message("not_answered", replies.NOT_ANSWERED)
            yield _done("not_found")
            return
        check = check_citations(written.text, len(numbered.sources), written.cut_short)
        _log_answer(user_id, written, check, len(numbered.sources))
        yield StoredEvent(event="citations", data=check.data())
        yield _done("answer")

    async def _refuse(self, user_id: int, reason: str) -> None:
        await self._strikes.add_strike(user_id)  # logs the block itself when this strike blocks
        logger.warning("security: user %d refused (%s)", user_id, reason)


def _sse(event: StoredEvent) -> ServerSentEvent:
    return ServerSentEvent(event=event.event, data=event.data)


def _message(kind: str, text: str) -> StoredEvent:
    return StoredEvent(event="message", data={"kind": kind, "text": text})


def _error(code: str, message: str) -> StoredEvent:
    return StoredEvent(event="error", data={"code": code, "message": message})


def _done(outcome: str) -> StoredEvent:
    return StoredEvent(event="done", data={"outcome": outcome})


def _log_answer(user_id: int, written: AnswerDone, check: CitationCheck | None, sources: int) -> None:
    """Times, tokens and counts for M8 and R3 (R2 design 11.3); never the question or the answer."""
    first_words = "-" if written.first_words_seconds is None else f"{written.first_words_seconds:.2f} s"
    logger.info(
        "ask: user %d, answer first words %s, answer %.2f s, %d in / %d out tokens, cited %d of %d, unknown %d, "
        "cut short %s, outcome %s",
        user_id, first_words, written.seconds, written.input_tokens, written.output_tokens,
        len(check.cited) if check else 0, sources, len(check.unknown) if check else 0, written.cut_short,
        "answer" if written.answered else "not_answered",
    )


def _joined(events: list[StoredEvent]) -> list[StoredEvent]:
    """The answer's pieces as one event: the same text, less to store and replay (R2 design 9)."""
    joined: list[StoredEvent] = []
    for event in events:
        if event.event == "answer" and joined and joined[-1].event == "answer":
            joined[-1] = StoredEvent(event="answer", data={"text": joined[-1].data["text"] + event.data["text"]})
        else:
            joined.append(event)
    return joined


def _used_fallback(events: list[StoredEvent]) -> bool:
    """A fallback plan means the model call failed; asking again should try the model again, not replay this."""
    return any(event.event == "plan" and event.data["fallback"] for event in events)


def _period(period: Period | None) -> dict[str, str] | None:
    return None if period is None else {"from": period.start.isoformat(), "to": period.end.isoformat()}


def _plan_data(plan: QueryPlan, groups: list[SearchGroup]) -> dict[str, Any]:
    return {
        "intent": plan.intent.value,
        "fallback": plan.fallback,
        "standalone_question": plan.standalone_question,
        "groups": [
            {"name": group.name, "period": _period(group.period), "scope": group.scope.value, "queries": group.texts}
            for group in groups
        ],
    }


def _results_data(numbered: NumberedResults) -> dict[str, Any]:
    return {
        "groups": [
            {
                "name": result.group.name,
                "period": _period(result.group.period),
                # [] : nothing found for this group
                "chunks": [_chunk_data(item, numbered.numbers[item.chunk.id]) for item in result.chunks],
            }
            for result in numbered.groups
        ]
    }


def _chunk_data(item: ResultChunk, number: int) -> dict[str, Any]:
    chunk = item.chunk
    return {
        "number": number,  # the n of [n] in the answer (R2 design 4)
        "shared": chunk.shared,  # shared library or the user's own document (K17)
        "chunk_id": chunk.id,
        "document_id": chunk.document_id,
        "version_id": chunk.version_id,
        "title": chunk.title,
        "version_number": chunk.version_number,
        "effective_from": chunk.effective_from.isoformat(),
        "effective_to": chunk.effective_to.isoformat() if chunk.effective_to else None,
        "chunk_index": chunk.chunk_index,
        "text": chunk.text,
        "score": round(item.score, 4),
        "matched_queries": item.matched_texts,  # positions in the plan event's "queries" of this group
    }
