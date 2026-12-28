"""Contratti delle sole dipendenze esterne del servizio. Nessuno accetta un prompt remoto."""
from typing import Any, Protocol

from ..domain.encoder import TextEncoder
from ..domain.models import Catalog
from ..domain.ratings import Ratings


class LocalReader(TextEncoder, Protocol):
    state: str

    def touch(self) -> None: ...
    def load(self) -> None: ...


class CatalogSource(Protocol):
    def get(self) -> Catalog: ...
    def status(self) -> dict[str, Any]: ...


class RatingsSource(Protocol):
    def get(self) -> Ratings: ...
