"""Server web: pubblica la pagina compilata e le API."""
import logging
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from ..core.config import Config
from ..core.paths import FRONTEND_BUILD
from ..services.advisor import AdviceService
from .api import create_api
from .errors import add_error_handlers

logger = logging.getLogger(__name__)


BUILD_MISSING_PAGE = Path(__file__).with_name("build_missing.html")
QUIET_ROUTES = {"/api/status", "/api/wake"}


class Frontend(StaticFiles):
    """I file in assets hanno un nome diverso a ogni versione e si possono conservare.

    La pagina invece va ricontrollata: una copia vecchia citerebbe file che non esistono più.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        is_asset = Path(path).parts[:1] == ("assets",)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if is_asset else "no-cache"
        )
        return response


def create_app(config: Config, advisor: AdviceService, build: Path = FRONTEND_BUILD) -> FastAPI:
    # La documentazione si apre nel browser, che non può mandare il codice di accesso: con un codice si spegne
    is_open = not config.api_token
    app = FastAPI(
        title="AI Router", redoc_url=None,
        docs_url="/api/docs" if is_open else None, openapi_url="/api/openapi.json" if is_open else None,
    )
    app.include_router(create_api(advisor, config.api_token))
    add_error_handlers(app)

    @app.middleware("http")
    async def log_api_request(request: Request, call_next) -> Response:
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        started = time.perf_counter()
        response = await call_next(request)
        # Il percorso dichiarato, mai quello digitato: non riporta testo arbitrario nei log.
        route = getattr(request.scope.get("route"), "path", None) or "/api/(non riconosciuta)"
        fields = {
            "method": request.method,
            "path": route,
            "status": response.status_code,
            "duration_ms": round(1000 * (time.perf_counter() - started), 1),
        }
        logger.log(logging.DEBUG if route in QUIET_ROUTES else logging.INFO, "Richiesta API completata", extra={"fields": fields})
        return response

    @app.get("/frontend", include_in_schema=False)
    @app.get("/frontend/", include_in_schema=False)
    def old_address() -> RedirectResponse:
        return RedirectResponse("/")

    # Si pubblica solo la build: la cartella dei sorgenti può contenere un file .env
    if (build / "index.html").is_file():
        app.mount("/", Frontend(directory=build, html=True), name="frontend")
    else:
        logger.warning("Pagina non compilata: manca %s", build / "index.html")

        @app.get("/", include_in_schema=False)
        def build_missing() -> FileResponse:
            return FileResponse(BUILD_MISSING_PAGE, status_code=503, media_type="text/html")

    return app
