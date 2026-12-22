"""Writes the answer with one streamed model call (R2 design 6; D54, D55, D57): holds back the start until it is
clear the reply isn't NO_ANSWER, bounds the whole call by a deadline, and closes the model's stream when the caller
stops, so no more tokens are paid for."""

import asyncio
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from claimwise.modules.retrieval import answer_prompt
from claimwise.modules.retrieval.answer_prompt import NO_ANSWER
from claimwise.modules.retrieval.chat_model import (
    ChatModelError,
    StreamEnd,
    TextStreamModel,
)
from claimwise.modules.retrieval.query_planner import Intent
from claimwise.modules.retrieval.sources import Source

_WRAPPING = " \t\n`*\"'"  # what a model may put around the marker: `NO_ANSWER`, "NO_ANSWER"


class AnswerUnavailableError(Exception):
    """The call failed, timed out, was blocked or answered nothing. Never holds the question or the answer."""


@dataclass(frozen=True)
class AnswerPiece:
    text: str  # to send as an `answer` event


@dataclass(frozen=True)
class AnswerDone:
    """Always the last item."""

    answered: bool  # False: the model replied NO_ANSWER
    text: str  # the whole answer; "" when not answered. Memory only: never logged
    cut_short: bool
    input_tokens: int
    output_tokens: int
    first_words_seconds: float | None  # None when not answered
    seconds: float


class Marker(StrEnum):
    IS = "is"  # the reply is the NO_ANSWER marker
    MAYBE = "maybe"  # too short to tell: keep holding
    NOT = "not"  # a real answer


def marker_state(text: str) -> Marker:
    """At most len("NO_ANSWER") characters are ever held, inside design 6's 16. Case matters: "No, cataract…" is an
    answer from its second character."""
    start = text.lstrip(_WRAPPING)
    if start.startswith(NO_ANSWER):
        return Marker.IS
    if NO_ANSWER.startswith(start):
        return Marker.MAYBE
    return Marker.NOT


class AnswerWriter:
    def __init__(self, model: TextStreamModel, max_tokens: int, timeout_seconds: float) -> None:
        self._model = model
        self._max_tokens = max_tokens
        self._timeout_seconds = timeout_seconds

    async def write(
        self, question: str, as_of: date, intent: Intent, sources: list[Source], many_groups: bool
    ) -> AsyncGenerator[AnswerPiece | AnswerDone]:
        """AnswerPiece items, then one AnswerDone. Raises AnswerUnavailableError, possibly after some pieces were sent:
        the web app then removes the partial answer (D57)."""
        user = answer_prompt.message(question, as_of, intent, sources, many_groups)
        started = time.perf_counter()
        # One deadline for the whole call; each wait for a piece gets what is left of it. A timeout around the whole
        # generator body would also count, and could fire in, the time our caller spends between pieces.
        deadline = asyncio.get_running_loop().time() + self._timeout_seconds
        stream = self._model.stream_text(answer_prompt.SYSTEM, user, self._max_tokens)
        held = ""
        parts: list[str] = []
        released = no_answer = False
        first_words: float | None = None
        end: StreamEnd | None = None
        try:
            while True:
                try:
                    async with asyncio.timeout_at(deadline):
                        item = await anext(stream)
                except StopAsyncIteration:
                    break
                except TimeoutError as error:
                    raise AnswerUnavailableError(f"took longer than {self._timeout_seconds:g} s") from error
                except ChatModelError as error:
                    raise AnswerUnavailableError(str(error)) from error
                if isinstance(item, StreamEnd):
                    end = item
                    continue
                if no_answer:
                    continue  # read on for the token counts only; nothing more is shown
                parts.append(item.text)
                if released:
                    yield AnswerPiece(item.text)
                    continue
                held += item.text
                state = marker_state(held)
                if state is Marker.IS:
                    no_answer = True
                elif state is Marker.NOT:
                    released = True
                    first_words = time.perf_counter() - started
                    yield AnswerPiece(held)
        finally:
            await stream.aclose()  # also when our caller closed us: the provider stops writing (design 6.4)
        if end is None:
            raise AnswerUnavailableError("the stream ended without its last part")
        if not released and not no_answer:
            if not held.strip():
                raise AnswerUnavailableError("answered only spaces")
            # A whole reply shorter than the marker that isn't the marker ("NO"): it is an answer.
            released = True
            first_words = time.perf_counter() - started
            yield AnswerPiece(held)
        yield AnswerDone(
            answered=not no_answer,
            text="" if no_answer else "".join(parts),
            cut_short=end.cut_short,
            input_tokens=end.input_tokens,
            output_tokens=end.output_tokens,
            first_words_seconds=first_words,
            seconds=time.perf_counter() - started,
        )
