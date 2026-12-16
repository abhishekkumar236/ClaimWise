"""One question, start to end, as a stream of events (design 7, D34): cache, rules, the model (label + plan), search,
results. Every stream ends with exactly one `done` event, also after a failure."""

import logging
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from fastapi.sse import ServerSentEvent

from claimwise.modules.limits.strike_tracker import StrikeTracker
from claimwise.modules.retrieval import replies
from claimwise.modules.retrieval.ask_cache import AskCache, StoredEvent
from claimwise.modules.retrieval.gate_rules import GateRules, RuleVerdict
from claimwise.modules.retrieval.query_planner import (
    Label,
    Period,
    QueryPlan,
    QueryPlanner,
)
from claimwise.modules.retrieval.retriever import (
    GroupResult,
    ResultChunk,
    Retriever,
    SearchGroup,
    SearchOptions,
    SearchUnavailableError,
)
from claimwise.modules.retrieval.schemas import AskRequest

logger = logging.getLogger(__name__)

_REPLIES = {
    Label.GREETING: ("greeting", replies.GREETING),
    Label.OUT_OF_SCOPE: ("out_of_scope", replies.OUT_OF_SCOPE),
}
_ATTACKS = {Label.PROMPT_INJECTION, Label.HARMFUL}
# Refusals are not cached (each one must add a strike), nor errors (asking again should try again).
_CACHED_OUTCOMES = {"results", "not_found", "reply"}


@dataclass(frozen=True)
class AskSwitches:
    """The server's switches (config). A request can turn a part off, never on."""

    variations: bool
    subqueries: bool
    step_back: bool
    limit: int  # chunks per answer when the request names none


class AskService:
    def __init__(
        self,
        rules: GateRules,
        planner: QueryPlanner,
        retriever: Retriever,
        strikes: StrikeTracker,
        cache: AskCache,
        switches: AskSwitches,
    ) -> None:
        self._rules = rules
        self._planner = planner
        self._retriever = retriever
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
        key = self._cache.key(user_id, {"question": request.question, **asdict(options)})
        cached = await self._cache.get(key)
        if cached is not None:
            logger.info("ask: user %d, answered from the cache", user_id)
            for event in cached:
                yield _sse(event)
            return

        events: list[StoredEvent] = []
        try:
            async for event in self._answer(user_id, request.question, options, today):
                events.append(event)
                yield _sse(event)
        except Exception:
            # A bug, not a known failure: the stream still ends properly, and the log has the details.
            logger.exception("ask: user %d, failed", user_id)
            yield _sse(_error("internal_error", replies.INTERNAL_ERROR))
            yield _sse(_done("error"))
            return
        if events[-1].data["outcome"] in _CACHED_OUTCOMES and not _used_fallback(events):
            await self._cache.put(key, events)

    async def _answer(
        self, user_id: int, question: str, options: SearchOptions, today: date
    ) -> AsyncIterator[StoredEvent]:
        verdict = self._rules.check(question)
        if verdict == RuleVerdict.GREETING:
            yield _message("greeting", replies.GREETING)
            yield _done("reply")
            return
        if verdict == RuleVerdict.ATTACK:
            await self._refuse(user_id, "rule " + ", ".join(self._rules.attack_patterns_in(question)))
            yield _message("refused", replies.REFUSED)
            yield _done("refused")
            return

        yield StoredEvent(event="stage", data={"stage": "planning"})
        started = time.perf_counter()
        decision = await self._planner.decide(question, today)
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

        groups = self._retriever.search_groups(plan, question, options)
        yield StoredEvent(event="plan", data=_plan_data(plan, groups))
        yield StoredEvent(event="stage", data={"stage": "searching"})
        started = time.perf_counter()
        try:
            results = await self._retriever.retrieve(groups, plan.intent, question, user_id, options)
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
        yield StoredEvent(event="results", data=_results_data(results))
        yield _done("results")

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


def _used_fallback(events: list[StoredEvent]) -> bool:
    """A fallback plan means the model call failed; asking again should try the model again, not replay this."""
    return any(event.event == "plan" and event.data["fallback"] for event in events)


def _period(period: Period | None) -> dict[str, str] | None:
    return None if period is None else {"from": period.start.isoformat(), "to": period.end.isoformat()}


def _plan_data(plan: QueryPlan, groups: list[SearchGroup]) -> dict[str, Any]:
    return {
        "intent": plan.intent.value,
        "fallback": plan.fallback,
        "groups": [
            {"name": group.name, "period": _period(group.period), "scope": group.scope.value, "queries": group.texts}
            for group in groups
        ],
    }


def _results_data(results: list[GroupResult]) -> dict[str, Any]:
    return {
        "groups": [
            {
                "name": result.group.name,
                "period": _period(result.group.period),
                "chunks": [_chunk_data(item) for item in result.chunks],  # [] : nothing found for this group
            }
            for result in results
        ]
    }


def _chunk_data(item: ResultChunk) -> dict[str, Any]:
    chunk = item.chunk
    return {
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
