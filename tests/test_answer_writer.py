"""The streamed answer (R2 design 6): hold-back for NO_ANSWER, failures before and after the first piece, the
deadline, cut short, and stopping the model when the caller leaves. A fake model streams; M8 runs the real one."""

import json
from datetime import date

import pytest
from helpers import FakeAnswerModel

from claimwise.embeddings.qdrant_store import FoundChunk
from claimwise.modules.retrieval.answer_writer import (
    AnswerDone,
    AnswerPiece,
    AnswerUnavailableError,
    AnswerWriter,
    Marker,
    marker_state,
)
from claimwise.modules.retrieval.chat_model import ChatModelError
from claimwise.modules.retrieval.query_planner import Intent
from claimwise.modules.retrieval.sources import Source

QUESTION = "Is my mother's cataract surgery covered?"  # stands for a question with personal details
TODAY = date(2026, 12, 16)


def source(number: int) -> Source:
    chunk = FoundChunk(
        id=f"c{number}",
        score=0.5,
        document_id="d",
        version_id="v",
        version_number=1,
        title="Sample Family Health Plan",
        chunk_index=number,
        text=f"Clause {number}: cataract has a waiting period of 24 months.",
        effective_from=date(2024, 4, 1),
        effective_to=None,
        shared=False,
    )
    return Source(number, chunk, "Cataract")


SOURCES = [source(1), source(2)]


def writer(model: FakeAnswerModel, timeout: float = 5) -> AnswerWriter:
    return AnswerWriter(model, max_tokens=1000, timeout_seconds=timeout)


async def run(model: FakeAnswerModel, timeout: float = 5) -> list[AnswerPiece | AnswerDone]:
    stream = writer(model, timeout).write(QUESTION, TODAY, Intent.LOOKUP, SOURCES, many_groups=False)
    return [item async for item in stream]


def shown(items: list[AnswerPiece | AnswerDone]) -> list[str]:
    return [item.text for item in items if isinstance(item, AnswerPiece)]


def done(items: list[AnswerPiece | AnswerDone]) -> AnswerDone:
    last = items[-1]
    assert isinstance(last, AnswerDone)
    return last


async def test_an_answer_is_passed_on_piece_by_piece() -> None:
    pieces = ["The waiting ", "period is ", "24 months [1]."]
    items = await run(FakeAnswerModel(pieces))

    assert shown(items) == pieces
    result = done(items)
    assert result.answered and result.text == "The waiting period is 24 months [1]."
    assert not result.cut_short and (result.input_tokens, result.output_tokens) == (4500, 200)
    assert result.first_words_seconds is not None and result.seconds >= result.first_words_seconds


@pytest.mark.parametrize(
    "pieces",
    [["NO_ANSWER"], ["NO", "_ANS", "WER"], ["`NO_ANSWER`"], ["  NO_ANSWER\n"], ["NO_ANSWER", " (none of them)"]],
    ids=["one piece", "split", "backticks", "spaces", "with more text"],
)
async def test_the_marker_is_not_answered_and_nothing_is_shown(pieces: list[str]) -> None:
    items = await run(FakeAnswerModel(pieces))

    assert shown(items) == []
    result = done(items)
    assert not result.answered and result.text == "" and result.first_words_seconds is None
    assert result.output_tokens == 200  # read to the end for the counts


async def test_an_answer_that_starts_with_no_is_shown_at_once() -> None:
    items = await run(FakeAnswerModel(["No", ", cataract is not covered in year one [1]."]))

    assert shown(items) == ["No", ", cataract is not covered in year one [1]."]
    assert done(items).answered


async def test_an_answer_that_starts_like_the_marker_is_held_then_shown_whole() -> None:
    items = await run(FakeAnswerModel(["NO", " claim bonus is 5% [1]."]))

    assert shown(items) == ["NO claim bonus is 5% [1]."]
    assert done(items).text == "NO claim bonus is 5% [1]."


async def test_a_whole_reply_shorter_than_the_marker_is_an_answer() -> None:
    items = await run(FakeAnswerModel(["NO"]))
    assert shown(items) == ["NO"] and done(items).answered


async def test_a_reply_of_only_spaces_is_unavailable() -> None:
    with pytest.raises(AnswerUnavailableError, match="only spaces"):
        await run(FakeAnswerModel(["  ", "\n"]))


async def test_cut_short_is_reported() -> None:
    assert done(await run(FakeAnswerModel(["A long answer [1]"], cut_short=True))).cut_short


async def test_a_failure_before_the_first_piece_is_unavailable() -> None:
    model = FakeAnswerModel(ChatModelError("some-model failed: InternalServerError"))
    with pytest.raises(AnswerUnavailableError, match="InternalServerError"):
        await run(model)


async def test_a_failure_after_the_first_piece_is_unavailable_after_the_pieces_sent() -> None:
    model = FakeAnswerModel(["Cataract ", "is covered ", "after 24 months [1]."], fail_after=2)
    stream = writer(model).write(QUESTION, TODAY, Intent.LOOKUP, SOURCES, many_groups=False)
    sent: list[str] = []
    with pytest.raises(AnswerUnavailableError, match="half-way"):
        async for item in stream:
            assert isinstance(item, AnswerPiece)
            sent.append(item.text)
    assert sent == ["Cataract ", "is covered "]
    assert model.closed


async def test_the_deadline_bounds_the_whole_call_not_each_piece() -> None:
    model = FakeAnswerModel(["a "] * 5, delay_seconds=0.1)  # each piece is quick; all five are not
    with pytest.raises(AnswerUnavailableError, match="took longer than 0.25 s"):
        await run(model, timeout=0.25)
    assert model.closed and model.requested < 5


async def test_leaving_stops_the_model() -> None:
    model = FakeAnswerModel(["The waiting period "] + ["is long "] * 19)
    stream = writer(model).write(QUESTION, TODAY, Intent.LOOKUP, SOURCES, many_groups=False)

    first = await anext(stream)
    await stream.aclose()  # what happens when the browser closes the stream

    assert first == AnswerPiece("The waiting period ")
    assert model.closed and model.requested == 1


async def test_the_model_gets_the_rules_and_the_question_with_numbered_sources() -> None:
    model = FakeAnswerModel(["Yes [1]."])
    await run(model)

    system, user = model.calls[0]
    assert "NO_ANSWER" in system
    message = json.loads(user)
    assert message["question"] == QUESTION and [source["n"] for source in message["sources"]] == [1, 2]


@pytest.mark.parametrize(
    ("text", "state"),
    [("", Marker.MAYBE), ("N", Marker.MAYBE), (" NO_A", Marker.MAYBE), ("NO_ANSWER", Marker.IS),
     ("No", Marker.NOT), ("NO ", Marker.NOT), ("The", Marker.NOT)],
)
def test_the_marker_is_told_apart_from_an_answer(text: str, state: Marker) -> None:
    assert marker_state(text) is state
