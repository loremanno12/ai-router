"""Errori HTTP: codici stabili per la pagina, dettagli privati esclusi dalla risposta."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..core.errors import CatalogError

logger = logging.getLogger(__name__)

class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

def _failure(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)

def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def known_error(_: Request, error: ApiError) -> JSONResponse:
        return _failure(error.status, error.code, error.message)

    @app.exception_handler(CatalogError)
    def no_catalog(_: Request, error: CatalogError) -> JSONResponse:
        return _failure(503, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        public = {"prompt", "priority", "creators", "ui_lang", "details", "keep", "accept"}
        fields = sorted({part for issue in error.errors() for part in issue.get("loc", ()) if part in public})
        message = "Valori non validi: " + ", ".join(fields) if fields else "Controlla i campi della richiesta"
        return _failure(422, "invalid_request", message)

    @app.exception_handler(Exception)
    def unexpected(request: Request, error: Exception) -> JSONResponse:
        logger.error("Richiesta non completata", exc_info=error)
        return _failure(500, "internal_error", "Errore interno del server")
