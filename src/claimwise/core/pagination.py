from typing import Annotated

from fastapi import Query

# `?offset=` of every list. Postgres's OFFSET is a BIGINT: a bigger number made the database driver raise an error
# (a 500), so refuse it here (422). Each list sets its own `limit` maximum.
Offset = Annotated[int, Query(ge=0, le=2**63 - 1)]
