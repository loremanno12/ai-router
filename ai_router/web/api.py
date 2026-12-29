"""Sette route JSON sincrone; FastAPI esegue il lavoro bloccante nel proprio thread pool."""
import hmac
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header
from fastapi.responses import Response
from pydantic import BaseModel, BeforeValidator, Field

from ..domain.text import MAX_PROMPT_LENGTH, check_prompt
from ..services.advisor import AdviceService
from .errors import ApiError


def _whole(text: Any) -> Any:
    """Senza i mezzi caratteri, come un'emoji tagliata: non si possono né contare né rispedire."""
    return text.encode("utf-8", "ignore").decode() if isinstance(text, str) else text


Text = Annotated[str, BeforeValidator(_whole)]
Word = Annotated[Text, Field(max_length=48)]


class ImproveRequest(BaseModel):
    prompt: Text
    ui_lang: Literal["it", "en"] = "it"
    # Parole di cui l'utente ha annullato la correzione
    keep: list[Word] = Field(default_factory=list, max_length=50)
    # Correzioni proposte e scelte dall'utente: com'era scritta la parola -> come va scritta
    accept: dict[Word, Word] = Field(default_factory=dict, max_length=50)
    # I campi compilati nella pagina: nome del campo -> testo
    details: dict[Word, Annotated[Text, Field(max_length=MAX_PROMPT_LENGTH)]] = Field(default_factory=dict, max_length=20)


class AdviseRequest(ImproveRequest):
    priority: Literal["economy", "balanced", "quality"] = "balanced"
    creators: list[str] = Field(default_factory=list, max_length=200)


def _check(request: ImproveRequest) -> None:
    problem = check_prompt(request.prompt)
    if problem:
        raise ApiError(422, *problem)
    if len(request.prompt) + sum(map(len, request.details.values())) > MAX_PROMPT_LENGTH:
        raise ApiError(422, "prompt_too_long", "Il prompt e i dettagli sono troppo lunghi")


def create_api(advisor: AdviceService, token: str = "") -> APIRouter:
    def check_token(x_ai_router_token: str = Header(default="")) -> None:
        """Se AI_ROUTER_TOKEN è impostato, ogni richiesta deve portarlo.

        Un'intestazione è fatta di byte, che qui arrivano letti come latin-1. La pagina e curl mandano UTF-8,
        altri programmi le lettere accentate in latin-1: valgono tutti e due.
        """
        sent = x_ai_router_token.encode("latin-1", "ignore"), x_ai_router_token.encode()
        if token and not any([hmac.compare_digest(form, token.encode()) for form in sent]):
            raise ApiError(401, "unauthorized", "Token mancante o sbagliato")

    api = APIRouter(prefix="/api", dependencies=[Depends(check_token)])

    @api.post("/advise")
    def advise(request: AdviseRequest) -> dict[str, Any]:
        """Il modello consigliato e il prompt composto dal programma. Risponde subito."""
        _check(request)
        return advisor.advise(
            request.prompt, request.priority, request.creators, request.ui_lang, request.details, request.keep,
            request.accept,
        )

    @api.post("/improve")
    def improve(request: ImproveRequest) -> dict[str, Any]:
        """Il prompt scritto dal modello remoto, se è configurato: serve qualche secondo."""
        _check(request)
        return advisor.improve(request.prompt, request.ui_lang, request.details, request.keep, request.accept)

    @api.post("/wake", status_code=204)
    def wake() -> Response:
        advisor.wake()
        return Response(status_code=204)

    @api.get("/creators")
    def creators() -> dict[str, Any]:
        return {"creators": advisor.creators()}

    @api.get("/models")
    def models() -> dict[str, Any]:
        return advisor.overview()

    @api.get("/status")
    def status() -> dict[str, Any]:
        return advisor.status()

    @api.get("/metrics")
    def metrics() -> dict[str, Any]:
        return advisor.metrics()

    return api
