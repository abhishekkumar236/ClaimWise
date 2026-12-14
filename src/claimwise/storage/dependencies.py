from typing import Annotated

from fastapi import Depends, Request

from claimwise.storage.storage import Storage


def get_storage(request: Request) -> Storage:
    storage: Storage = request.app.state.storage  # created once in create_app()
    return storage


StorageDep = Annotated[Storage, Depends(get_storage)]
