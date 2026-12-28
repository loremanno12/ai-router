"""Percorso di import mantenuto per compatibilità."""

from .core.paths import (
    MODEL_DIR,
)
from .providers.local_model import (
    OnDemandModel,
)

__all__ = [
    "MODEL_DIR",
    "OnDemandModel",
]
