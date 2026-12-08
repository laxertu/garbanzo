from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from connect4_api.api.errors import install_error_handlers
from connect4_api.api.routes import mods_router, router
from connect4_api.events import EricPublisher
from connect4_api.service import GameService
from connect4_api.settings import Settings

STATIC = Path(__file__).parent.parent / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    publisher = EricPublisher()
    service = GameService(settings, publisher)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        await service.shutdown()  # closes every session, which ends open event streams

    app = FastAPI(title="Connect 4 API", version="2.0.0", lifespan=lifespan)
    app.state.service = service
    app.state.publisher = publisher
    app.include_router(router)
    app.include_router(mods_router)
    install_error_handlers(app)

    @app.get("/", include_in_schema=False)
    async def client() -> FileResponse:
        return FileResponse(STATIC / "client.html")

    @app.get("/health", tags=["Health"])
    async def health() -> dict:
        return {"status": "ok", "sessions": len(service.list())}

    return app
