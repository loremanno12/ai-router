"""Orchestrazione e stato condiviso: un'istanza per processo del server."""
import logging
import time
from collections import Counter
from threading import Lock, Thread
from typing import Any, Collection, Mapping, Optional

from ..core.config import Config
from ..core.errors import CatalogError
from ..domain.analysis import load_tasks
from ..domain.text import MAX_PROMPT_LENGTH
from .ports import CatalogSource, LocalReader, RatingsSource
from .presentation import Presenter, describe_improvement
from .prompt import PromptService
from .recommendations import Attribution, RecommendationService

logger = logging.getLogger(__name__)


class AdviceService:
    def __init__(
        self, config: Config, model: LocalReader, catalog: CatalogSource, arena: RatingsSource,
        catalog_info: Attribution, ratings_info: Attribution,
    ) -> None:
        self.config = config
        self.model = model
        self.catalog = catalog
        self.arena = arena
        tasks = load_tasks()
        self._prompts = PromptService(tasks, model, config.confidence_threshold)
        self._presenter = Presenter(tasks)
        self._selection = RecommendationService(config, tasks, catalog, arena, catalog_info, ratings_info, self._presenter)
        self._waking = Lock()
        self._loading = Lock()
        self._counting = Lock()
        self._counts: Counter[str] = Counter()
        self._seconds = 0.0

    def wake(self) -> None:
        """Qualcuno ha aperto la pagina: prepara modello e dati mentre scrive."""
        self.model.touch()
        if not self._waking.acquire(blocking=False):
            return  # lo sta già facendo

        def work() -> None:
            try:
                self.model.load()
            except Exception:
                logger.exception("Il modello che legge i prompt non si carica")
            finally:
                self._waking.release()

        Thread(target=work, name="wake", daemon=True).start()
        self.load_data()

    def load_data(self) -> None:
        """Prepara i dati dei modelli senza far aspettare chi chiama."""

        if not self._loading.acquire(blocking=False):
            return

        def work() -> None:
            try:
                self.arena.get()
                self.catalog.get()
            except CatalogError:
                pass  # lo stato del catalogo espone il codice stabile
            finally:
                self._loading.release()

        Thread(target=work, name="catalog", daemon=True).start()

    def status(self) -> dict[str, Any]:
        return {
            "demo": self.config.demo,
            "model": self.model.state,
            "catalog": self.catalog.status(),
            "max_prompt_length": MAX_PROMPT_LENGTH,
        }

    def metrics(self) -> dict[str, Any]:
        with self._counting:
            done = self._counts["requests"]
            return {
                "requests": done,
                "uncertain": self._counts["uncertain"],
                "without_model": self._counts["without_model"],
                "average_ms": round(1000 * self._seconds / done, 1) if done else 0.0,
            }

    def overview(self) -> dict[str, Any]:
        return self._selection.overview()

    def creators(self) -> list[dict[str, Any]]:
        return self._selection.creators()

    def advise(
        self,
        prompt: str,
        priority: str = "balanced",
        creators: Collection[str] = (),
        ui_language: str = "it",
        details: Optional[Mapping[str, str]] = None,
    ) -> dict[str, Any]:
        """Analisi, prompt migliorato e modello consigliato.

        `details` sono i campi compilati nella pagina. Se il catalogo manca, `advice` è None e
        `error` dice perché: il prompt migliorato arriva comunque.
        """
        started = time.perf_counter()
        prepared = self._prompts.prepare(prompt, ui_language, details)
        analysis, wanted = prepared.analysis, prepared.wanted

        advice = media = error = None
        inside = wanted.inside.kind if wanted and wanted.inside else None
        if wanted and wanted.kind.board:
            media = self._selection.recommend_media(wanted.kind, creators)
            if media is None:
                error = {"code": "no_models_for_creators", "message": "Nessun modello per i fornitori scelti"}
        else:
            try:
                advice = self._selection.recommend_text(analysis, priority, creators)
                if inside and inside.board:
                    target = self._selection.recommend_media(inside, creators)
                    if target:
                        best = target["ranking"][0]
                        advice["reasons"].append({"code": "then_use", "params": {"model": best["model"]}})
                        advice["source"]["votes"]["published"] = target["source"]["published"]
            except CatalogError as problem:
                error = {"code": problem.code, "message": problem.message}

        with self._counting:
            self._counts["requests"] += 1
            self._counts["uncertain"] += analysis.uncertain
            self._counts["without_model"] += error is not None
            self._seconds += time.perf_counter() - started
        return {
            "analysis": self._presenter.analysis(analysis, wanted),
            "improvement": describe_improvement(prepared.improvement, prompt, prepared.language),
            "advice": advice,
            "media": media,
            "error": error,
        }
