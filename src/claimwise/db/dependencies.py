from typing import Annotated

from fastapi import Depends, Request

from claimwise.db.database import Database, SessionFactory


def get_sessions(request: Request) -> SessionFactory:
    database: Database = request.app.state.database  # created once in create_app()
    return database.sessions


SessionsDep = Annotated[SessionFactory, Depends(get_sessions)]