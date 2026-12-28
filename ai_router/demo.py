"""Percorso di import mantenuto per compatibilità."""

from .providers.demo import (
    MODELS,
    DemoArena,
    DemoCatalog,
    model_entry,
)

__all__ = [
    "DemoArena",
    "DemoCatalog",
    "MODELS",
    "model_entry",
]
