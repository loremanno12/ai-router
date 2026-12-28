"""Percorso di import mantenuto per compatibilità."""

from .domain.skills import (
    SkillTable,
    read_name,
)

__all__ = [
    "SkillTable",
    "read_name",
]
