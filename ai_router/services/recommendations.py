"""Classifica modelli di testo o media attraverso sorgenti iniettate, mantenendo i crediti."""
from dataclasses import dataclass
from threading import Lock
from typing import Any, Collection, Mapping, Optional

from ..core.config import Config
from ..core.errors import CatalogError
from ..domain.deliverables import Kind
from ..domain.models import Catalog
from ..domain.ratings import Ratings, best_per_maker, maker_name, media_makers
from ..domain.request import TaskAnalysis
from ..domain.routing_policy import estimate_all, recommend
from ..domain.skills import SkillTable
from .ports import CatalogSource, RatingsSource
from .presentation import Presenter, reasons


@dataclass(frozen=True)
class Attribution:
    name: str
    url: str

TYPICAL_REQUEST = {"input_tokens": 100, "answer_tokens": 600}  # per la mappa dei modelli

class RecommendationService:
    def __init__(
        self, config: Config, tasks: Mapping[str, Any], catalog: CatalogSource, arena: RatingsSource,
        catalog_info: Attribution, ratings_info: Attribution, presenter: Presenter,
    ) -> None:
        self.config = config
        self._tasks = tasks
        self.catalog = catalog
        self.arena = arena
        self.catalog_info = catalog_info
        self.ratings_info = ratings_info
        self.presenter = presenter
        self._lock = Lock()
        self._table: Optional[tuple[Catalog, Ratings, SkillTable]] = None

    def creators(self) -> list[dict[str, Any]]:
        """I fornitori fra cui scegliere, con i modelli di testo (`models`) e di immagini e video (`media`).

        In fondo chi non ha modelli di testo. Solleva CatalogError se il catalogo non c'è.
        """
        media = media_makers(self.arena.get().ratings)
        counts = {maker.lower(): count for maker, count in media.items()}
        creators = [
            {**creator, "media": counts.get(maker_name(creator["name"]).lower(), 0)}
            for creator in self.catalog.get().creators()
        ]
        known = {maker_name(creator["name"]).lower() for creator in creators}  # le due fonti li scrivono in modo diverso
        others = sorted((maker for maker in media if maker.lower() not in known), key=str.casefold)
        return creators + [{"name": maker, "models": 0, "media": media[maker]} for maker in others]

    def overview(self) -> dict[str, Any]:
        """Tutti i modelli, con il costo di una richiesta tipica. Solleva CatalogError se non c'è."""
        found, table = self._models()
        average = {name: 1 / len(table.names) for name in table.names}
        candidates = estimate_all(
            found.models, table, average, self._tasks["choice"], **TYPICAL_REQUEST
        )
        return {
            "models": [candidate.to_point() for candidate in candidates],
            "source": self._source(found),
        }

    def _models(self) -> tuple[Catalog, SkillTable]:
        """Il catalogo e i voti di ogni modello, ricalcolati solo quando cambiano i dati."""
        found, boards = self.catalog.get(), self.arena.get()
        with self._lock:
            cached = self._table
            if cached is not None and cached[0] is found and cached[1] is boards:
                return found, cached[2]
            table = SkillTable.build(found.models, boards, self._tasks["skills"])
            self._table = (found, boards, table)
            return found, table

    def recommend_text(
        self, analysis: TaskAnalysis, priority: str, creators: Collection[str]
    ) -> dict[str, Any]:
        found, table = self._models()
        recommendation = recommend(
            found.models,
            table,
            analysis,
            priority,
            self._tasks,
            creators=creators,
            top_n=self.config.top_models,
        )
        if recommendation is None:
            raise CatalogError("no_models_for_creators", "Nessun modello per i fornitori scelti")
        return {
            "priority": priority,
            "needed_ability": round(recommendation.needed_ability * 100),
            "ranking": [
                self.presenter.candidate(candidate, analysis) for candidate in recommendation.ranking
            ],
            "models": [candidate.to_point() for candidate in recommendation.considered],
            "most_capable": self.presenter.candidate(recommendation.most_capable, analysis),
            "reasons": reasons(recommendation, analysis),
            "source": self._source(found),
        }

    def recommend_media(self, kind: Kind, creators: Collection[str]) -> Optional[dict[str, Any]]:
        """Per immagini e video: i modelli dedicati, secondo chi li ha confrontati su Arena."""
        boards = self.arena.get()
        ranked = best_per_maker(boards.ratings[kind.board], creators)
        if not ranked:
            return None
        return {
            "board": kind.board,
            "ranking": [
                {
                    "model": name,
                    "creator": maker_name(rating.maker),
                    "votes": rating.votes,
                    "place": place,
                }
                for name, rating, place in ranked[: self.config.top_models]
            ],
            "total": len(boards.ratings[kind.board]),
            "source": self._votes_source(boards, kind.board),
        }

    def _source(self, found: Catalog) -> dict[str, Any]:
        return {
            "demo": self.config.demo,
            "name": self.catalog_info.name,
            "url": self.catalog_info.url,
            "index_version": found.index_version,
            "fetched_at": found.fetched_at_iso,
            "stale": found.stale,
            "models": len(found.models),
            "votes": self._votes_source(self.arena.get()),
        }

    def _votes_source(self, boards: Ratings, board: str = "") -> dict[str, Any]:
        return {
            "demo": self.config.demo,
            "name": self.ratings_info.name,
            "url": self.ratings_info.url,
            "published": boards.dates.get(board, boards.published),
        }
