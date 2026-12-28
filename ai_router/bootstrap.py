"""Unico punto di assemblaggio: le dipendenze concrete si scelgono qui, mai nel dominio."""
from typing import Optional

from .core.config import Config
from .providers import arena as arena_data
from .providers import artificial_analysis as aa_data
from .providers.demo import DemoArena, DemoCatalog
from .providers.local_model import OnDemandModel
from .services.advisor import AdviceService
from .services.ports import CatalogSource, LocalReader, RatingsSource
from .services.recommendations import Attribution


class Advisor(AdviceService):
    """Costruttore compatibile: ciascuna dipendenza è sostituibile con un fake nei test."""

    def __init__(
        self, config: Config, model: Optional[LocalReader] = None,
        catalog: Optional[CatalogSource] = None, arena: Optional[RatingsSource] = None,
    ) -> None:
        if model is None:
            model = OnDemandModel(idle_seconds=config.model_idle_minutes * 60, threads=config.cpu_threads)
        if catalog is None:
            catalog = DemoCatalog() if config.demo else aa_data.ArtificialAnalysis(
                config.aa_api_key, config.aa_base_url, config.data_dir / "artificial_analysis.json",
                ttl_hours=config.aa_cache_hours, timeout=config.aa_timeout,
            )
        if arena is None:
            arena = DemoArena() if config.demo else arena_data.Arena(
                config.data_dir / "arena.json", refresh_days=config.arena_refresh_days,
            )
        super().__init__(
            config, model, catalog, arena,
            Attribution(aa_data.SOURCE_NAME, aa_data.SOURCE_URL),
            Attribution(arena_data.SOURCE_NAME, arena_data.SOURCE_URL),
        )
