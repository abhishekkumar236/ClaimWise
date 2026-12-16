"""The API prints ClaimWise's own INFO lines, such as the timings of /ask. M5's real run found them dropped: uvicorn
sets up only its own loggers, so `logger.info` from our code had nowhere to go."""

import subprocess
import sys

_BUILD_THE_APP_AND_LOG = """
import logging
from claimwise.main import create_app
create_app()
logging.getLogger("claimwise.modules.retrieval.ask_service").info("ask: user 1, visible")
"""


def test_the_api_prints_our_info_lines() -> None:
    # A new Python process, because pytest sets up logging itself and would hide the bug here.
    result = subprocess.run(
        [sys.executable, "-c", _BUILD_THE_APP_AND_LOG], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "INFO claimwise.modules.retrieval.ask_service: ask: user 1, visible" in result.stderr
