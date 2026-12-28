"""Percorso di import mantenuto per compatibilità."""

from .web.api import (
    AdviseRequest,
    create_api,
)
from .web.errors import (
    ApiError,
    add_error_handlers,
)

__all__ = [
    "AdviseRequest",
    "ApiError",
    "add_error_handlers",
    "create_api",
]
