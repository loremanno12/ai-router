"""Errori applicativi con codici stabili; i dettagli privati non viaggiano sulla rete."""
from typing import Optional


class CatalogError(Exception):
    """Il catalogo non è disponibile, ma il miglioramento del prompt può proseguire."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class WriterError(Exception):
    """Nessun modello remoto può scrivere il prompt adesso: resta quello composto dal programma."""

    def __init__(self, code: str, message: str, retry_at: Optional[float] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retry_at = retry_at  # secondi dal 1970, se si sa quando riprovare
