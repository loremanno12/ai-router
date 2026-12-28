"""Contratti delle dipendenze esterne del servizio. Solo `PromptWriter` manda fuori il testo della richiesta."""
from typing import Any, Callable, Mapping, Protocol, Sequence

from ..domain.encoder import TextEncoder
from ..domain.models import Catalog
from ..domain.ratings import Ratings
from ..domain.rewriting import Draft
from ..domain.spelling import Question


class LocalReader(TextEncoder, Protocol):
    """Il modello che capisce che cosa chiede il prompt."""

    state: str

    def touch(self) -> None: ...
    def load(self) -> None: ...


class LocalJudge(Protocol):
    """Il modello che dice quale parola sta meglio in una frase."""

    state: str

    def load(self) -> None: ...
    def __call__(self, questions: Sequence[Question], language: str) -> Sequence[Sequence[float]]: ...


class PromptWriter(Protocol):
    """Il modello remoto che scrive il prompt. `accept` controlla la bozza o la rifiuta con ValueError."""

    def status(self) -> dict[str, Any]: ...
    def write(self, messages: Sequence[Mapping[str, str]], accept: Callable[[Draft], Draft]) -> Draft: ...


class CatalogSource(Protocol):
    def get(self) -> Catalog: ...
    def status(self) -> dict[str, Any]: ...


class RatingsSource(Protocol):
    def get(self) -> Ratings: ...
