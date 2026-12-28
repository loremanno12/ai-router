"""Unico punto di assemblaggio: le dipendenze concrete si scelgono qui, mai nel dominio."""
from typing import Optional

from .core.config import Config
from .providers import arena as arena_data
from .providers import artificial_analysis as aa_data
from .providers.demo import DemoArena, DemoCatalog
from .providers.groq import GroqWriter
from .providers.local_model import OnDemandModel
from .providers.word_judge import WordJudge
from .services.advisor import AdviceService
from .services.ports import CatalogSource, LocalJudge, LocalReader, PromptWriter, RatingsSource
from .services.recommendations import Attribution


class Advisor(AdviceService):
    """Il servizio completo. Ciascuna dipendenza è sostituibile con un fake nei test."""

    def __init__(
        self, config: Config, model: Optional[LocalReader] = None,
        catalog: Optional[CatalogSource] = None, arena: Optional[RatingsSource] = None,
        judge: Optional[LocalJudge] = None, writer: Optional[PromptWriter] = None,
    ) -> None:
        idle_seconds = config.model_idle_minutes * 60
        if model is None:
            model = OnDemandModel(idle_seconds=idle_seconds, threads=config.cpu_threads)
        if judge is None:
            judge = WordJudge(idle_seconds=idle_seconds, threads=config.cpu_threads)
        if catalog is None:
            catalog = DemoCatalog() if config.demo else aa_data.ArtificialAnalysis(
                config.aa_api_key, config.aa_base_url, config.data_dir / "artificial_analysis.json",
                ttl_hours=config.aa_cache_hours, timeout=config.aa_timeout,
            )
        if arena is None:
            arena = DemoArena() if config.demo else arena_data.Arena(
                config.data_dir / "arena.json", refresh_days=config.arena_refresh_days,
            )
        if writer is None:
            writer = GroqWriter(config.groq_api_key, config.groq_base_url, config.groq_models, config.groq_timeout)
        super().__init__(
            config, model, catalog, arena,
            Attribution(aa_data.SOURCE_NAME, aa_data.SOURCE_URL),
            Attribution(arena_data.SOURCE_NAME, arena_data.SOURCE_URL),
            writer, judge,
        )
