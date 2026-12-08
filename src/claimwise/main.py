import uvicorn
from fastapi import FastAPI

from claimwise.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app_name": settings.app_name}

    return app



def main() -> None:
    # factory=True: uvicorn calls create_app() itself, so importing this module has no side effects.
    uvicorn.run(
        "claimwise.main:create_app",
        factory=True,
        port=8000,
        reload=True,
    )
