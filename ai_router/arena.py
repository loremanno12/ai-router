"""Percorso di import mantenuto per compatibilità."""

from .domain.ratings import (
    Rating,
    best_per_maker,
    maker_name,
    win_chance,
)
from .providers.arena import (
    BOARDS,
    PAGE_ROWS,
    SNAPSHOT_FILE,
    SOURCE_NAME,
    SOURCE_URL,
    Arena,
    Boards,
)

__all__ = [
    "Arena",
    "BOARDS",
    "Boards",
    "PAGE_ROWS",
    "Rating",
    "SNAPSHOT_FILE",
    "SOURCE_NAME",
    "SOURCE_URL",
    "best_per_maker",
    "maker_name",
    "win_chance",
]
