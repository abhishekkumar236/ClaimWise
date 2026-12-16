from collections.abc import AsyncIterable
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

from claimwise.core.config import get_settings
from claimwise.modules.auth.dependencies import LoggedInDep
from claimwise.modules.limits.dependencies import StrikeTrackerDep
from claimwise.modules.retrieval import replies
from claimwise.modules.retrieval.dependencies import AskServiceDep
from claimwise.modules.retrieval.schemas import AskRequest

router = APIRouter(tags=["ask"])


async def require_not_blocked(me: LoggedInDep, strikes: StrikeTrackerDep) -> None:
    """Runs before the stream starts, so a blocked user gets a plain 429 with Retry-After (design 7, step 3)."""
    seconds = await strikes.blocked_seconds(me.user_id)
    if seconds > 0:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "temporarily_blocked", "message": replies.BLOCKED},
            headers={"Retry-After": str(seconds)},
        )


@router.post("/ask", response_class=EventSourceResponse, dependencies=[Depends(require_not_blocked)])
async def ask(body: AskRequest, me: LoggedInDep, service: AskServiceDep) -> AsyncIterable[ServerSentEvent]:
    """Searches the documents the user may see and streams the answer as Server-Sent Events (design 12, D34):
    `stage`, `plan`, `results`, `message`, `error`, and always `done` last. Errors before the stream starts are
    plain HTTP errors: 401, 403 csrf_failed, 429 temporarily_blocked, 422."""
    today = datetime.now(ZoneInfo(get_settings().business_timezone)).date()  # the server's clock, never the device's
    async for event in service.ask(me.user_id, body, today):
        yield event
