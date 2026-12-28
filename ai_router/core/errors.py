"""Errori applicativi con codici stabili; i dettagli privati non viaggiano sulla rete."""

class CatalogError(Exception):
    """Il catalogo non è disponibile, ma il miglioramento del prompt può proseguire."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
