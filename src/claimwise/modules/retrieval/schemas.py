from datetime import date

from pydantic import BaseModel, Field, field_validator

from claimwise.core.config import get_settings
from claimwise.embeddings.qdrant_store import SearchMode
from claimwise.modules.retrieval.question_cleaner import QuestionCleaner

# Before cleaning: a bound on the work cleaning does. Cleaning can only shrink a text this much in practice
# (spaces, invisible characters); the real limit, max_question_chars, is checked on the cleaned text.
_RAW_LENGTH_FACTOR = 4


class AskRequest(BaseModel):
    """POST /ask (design 12). Only `question` is required."""

    question: str
    mode: SearchMode = SearchMode.HYBRID
    as_of: date | None = None  # None: today in India
    variations: bool = True  # the switches turn parts of the plan off (for comparing in R3, D32)
    subqueries: bool = True
    step_back: bool = True
    limit: int | None = Field(default=None, ge=1, le=30)  # None: retrieval_limit
    answer: bool = True  # False: clauses only (R1). Can't turn answers on when answer_enabled is off
    previous_questions: list[str] = Field(default_factory=list)  # oldest first; questions only, never answers (D60)

    @field_validator("question")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_question(value)

    @field_validator("previous_questions")
    @classmethod
    def _clean_previous(cls, values: list[str]) -> list[str]:
        """Cleaned and checked exactly like the question (R2 design 8.2)."""
        most = get_settings().max_previous_questions
        if len(values) > most:
            raise ValueError(f"at most {most} previous questions")
        return [_clean_question(value) for value in values]


def _clean_question(value: str) -> str:
    """The question as a person would read it (design 8.1): what the rules, the model and the search all see."""
    longest = get_settings().max_question_chars
    if len(value) > longest * _RAW_LENGTH_FACTOR:
        raise ValueError(f"the question is longer than {longest} characters")
    cleaned = QuestionCleaner().clean(value)
    if not cleaned:
        raise ValueError("the question is empty")
    if len(cleaned) > longest:
        raise ValueError(f"the question is longer than {longest} characters")
    return cleaned
