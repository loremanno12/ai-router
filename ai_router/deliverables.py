"""Percorso di import mantenuto per compatibilità."""

from .domain.deliverables import (
    DELIVERABLES_FILE,
    DeliverableReader,
    Kind,
    Reading,
    Wanted,
    load_deliverables,
)
from .domain.grammar import (
    PROMPT,
    is_typo,
)

__all__ = [
    "DELIVERABLES_FILE",
    "DeliverableReader",
    "Kind",
    "PROMPT",
    "Reading",
    "Wanted",
    "is_typo",
    "load_deliverables",
]
