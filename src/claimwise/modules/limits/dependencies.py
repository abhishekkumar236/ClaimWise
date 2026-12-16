from typing import Annotated

from fastapi import Depends

from claimwise.core.config import get_settings
from claimwise.core.dependencies import RedisDep
from claimwise.modules.limits.strike_tracker import StrikeTracker


def get_strike_tracker(redis: RedisDep) -> StrikeTracker:
    settings = get_settings()
    return StrikeTracker(redis, settings.strike_limit, settings.strike_window_minutes * 60, settings.block_minutes * 60)


StrikeTrackerDep = Annotated[StrikeTracker, Depends(get_strike_tracker)]
