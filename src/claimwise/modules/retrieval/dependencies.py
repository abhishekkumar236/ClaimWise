from typing import Annotated

from fastapi import Depends, Request

from claimwise.core.config import get_settings
from claimwise.core.dependencies import RedisDep
from claimwise.embeddings.embedder import Embedder
from claimwise.embeddings.qdrant_store import QdrantStore
from claimwise.modules.limits.dependencies import StrikeTrackerDep
from claimwise.modules.retrieval.answer_writer import AnswerWriter
from claimwise.modules.retrieval.ask_cache import AskCache
from claimwise.modules.retrieval.ask_service import AskService, AskSwitches
from claimwise.modules.retrieval.chat_model import ChatModel, TextStreamModel
from claimwise.modules.retrieval.gate_rules import GateRules
from claimwise.modules.retrieval.query_planner import QueryPlanner
from claimwise.modules.retrieval.reference_patterns import ReferencePatterns
from claimwise.modules.retrieval.retriever import Retriever

# The clients are created once in create_app(); tests replace these functions with fakes or test copies.


def get_chat_model(request: Request) -> ChatModel:
    chat_model: ChatModel = request.app.state.chat_model
    return chat_model


def get_answer_model(request: Request) -> TextStreamModel:
    model: TextStreamModel = request.app.state.answer_model
    return model


def get_search_embedder(request: Request) -> Embedder:
    embedder: Embedder = request.app.state.search_embedder
    return embedder


def get_vector_store(request: Request) -> QdrantStore:
    store: QdrantStore = request.app.state.vector_store
    return store


def get_ask_service(
    redis: RedisDep,
    strikes: StrikeTrackerDep,
    chat_model: Annotated[ChatModel, Depends(get_chat_model)],
    answer_model: Annotated[TextStreamModel, Depends(get_answer_model)],
    embedder: Annotated[Embedder, Depends(get_search_embedder)],
    store: Annotated[QdrantStore, Depends(get_vector_store)],
) -> AskService:
    settings = get_settings()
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
    switches = AskSwitches(
        variations=settings.query_variations_enabled,
        subqueries=settings.query_subqueries_enabled,
        step_back=settings.query_step_back_enabled,
        limit=settings.retrieval_limit,
        answer=settings.answer_enabled,
        context_tokens=settings.answer_context_tokens,
    )
    return AskService(
        GateRules(),
        QueryPlanner(chat_model, settings.max_query_groups, settings.query_variations, settings.max_question_chars),
        retriever,
        strikes,
        AskCache(redis, settings.ask_cache_seconds),
        switches,
        AnswerWriter(answer_model, settings.answer_max_tokens, settings.answer_timeout_seconds),
    )


AskServiceDep = Annotated[AskService, Depends(get_ask_service)]
