"""Avvio del server HTTP. Il deploy predefinito è Docker Compose; il browser non viene mai aperto.

    python -m ai_router.main          uso normale
    python -m ai_router.main --demo   prova con modelli inventati, senza chiave
"""
import argparse
import logging
import os
import socket
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .core.config import Config

logger = logging.getLogger(__name__)


def port_is_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family) as probe:
        try:
            if os.name == "posix":  # le connessioni appena chiuse non occupano la porta
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind((host, port))
        except OSError:
            return False
    return True


def run(config: "Config") -> None:
    """Avvia una sola istanza, senza lanciare applicazioni sull'host."""
    import uvicorn

    from .bootstrap import Advisor
    from .web.app import create_app

    if not port_is_free(config.host, config.port):
        sys.exit(
            f"La porta {config.port} è già occupata. Ferma l'altra istanza di AI Router "
            "oppure cambia SERVER_PORT."
        )

    advisor = Advisor(config)
    advisor.load_data()
    settings = uvicorn.Config(
        create_app(config, advisor), host=config.host, port=config.port,
        log_level="warning", access_log=False, log_config=None,
    )
    logger.info(
        "Server in ascolto",
        extra={"fields": {"host": config.host, "port": config.port, "demo": config.demo}},
    )
    uvicorn.Server(settings).run()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Router")
    parser.add_argument("--demo", action="store_true", help="usa modelli inventati, senza chiave")
    arguments = parser.parse_args()
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    try:
        from .core.config import Config
        from .core.logging import configure_logging

        config = Config.from_env(demo=arguments.demo)
        configure_logging(config.log_level)
        run(config)
    except ModuleNotFoundError as error:
        sys.exit(f"Manca la libreria {error.name}. Installa le dipendenze del progetto.")
    except ValueError as error:
        sys.exit(f"Configurazione non valida: {error}")


if __name__ == "__main__":
    main()
