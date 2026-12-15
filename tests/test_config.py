import pytest
from pydantic import ValidationError

from claimwise.core.config import Settings


@pytest.mark.parametrize("name", ["Asia/Kolkatta", "../etc/passwd", ""])
def test_an_unknown_business_timezone_stops_the_app_at_startup(name: str) -> None:
    with pytest.raises(ValidationError, match="unknown time zone"):
        Settings(business_timezone=name)
