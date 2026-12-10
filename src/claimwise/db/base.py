from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Parent of every table class; Alembic reads Base.metadata to compare tables."""
