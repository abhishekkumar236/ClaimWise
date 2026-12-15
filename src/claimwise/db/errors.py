from sqlalchemy.exc import IntegrityError


def violated_constraint(error: IntegrityError) -> str | None:
    """The name of the constraint that refused a write, e.g. "uq_users_email"; None if Postgres didn't say.
    asyncpg's own error (error.orig.__cause__) carries the name; SQLAlchemy's wrapper doesn't."""
    return getattr(error.orig.__cause__, "constraint_name", None) if error.orig else None
