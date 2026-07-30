"""
Punto di ingresso per il Sistema Router AI.
"""
import os
import logging
import sys
from pathlib import Path

# Applica i limiti di thread PRIMA di qualsiasi import numerico (torch/numpy)
def _bootstrap_thread_limits():
    cpu_threads = int(os.getenv("CPU_THREADS", "2"))
    thread_str = str(cpu_threads)
    for var in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ.setdefault(var, thread_str)


_bootstrap_thread_limits()

try:
    from dotenv import load_dotenv
    env_file = Path(__file__).resolve().parent / ".env"
    if env_file.exists():
        load_dotenv(env_file)
except ImportError:
    pass

from config import Config
from ollama_service import check_ollama_health
import nicegui_app as nicegui_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)

def _apply_thread_limits(cpu_threads: int) -> None:
     # Applica i limiti a PyTorch dopo l'import.
    try:
        import torch
        try:
            torch.set_num_threads(cpu_threads)
        except Exception as e:
            logger.warning('Could not set torch.set_num_threads: %s', e)
        try:
            torch.set_num_interop_threads(max(1, cpu_threads // 2))
        except Exception as e:
            logger.warning('Could not set torch.set_num_interop_threads: %s', e)
        logger.info("PyTorch threads requested: %d", cpu_threads)
    except ImportError:
        pass

def main() -> None:
    logger.info("=" * 60)
    logger.info("Avvio del Sistema Router AI (Semantic Routing)")
    logger.info("=" * 60)

    config = Config()

    # Applica i limiti PRIMA di qualsiasi import che carichi il modello
    _apply_thread_limits(config.CPU_THREADS)

    # FIX (doppia inizializzazione): l'inizializzazione di Config, ModelCache
    # e routing semantico avviene ora in un solo posto (nicegui_app.run),
    # che controlla internamente lo stato prima di caricare i modelli.
    # Qui creiamo solo il Config per applicare i limiti thread e loggare
    # lo stato di Ollama prima di avviare l'orchestratore.

    if check_ollama_health(config):
        logger.info("✓ Ollama disponibile")
    else:
        logger.warning("Ollama non disponibile - miglioramento prompt disabilitato")

    logger.info("Avvio NiceGUI orchestrator sulla porta 7860")
    logger.info("=" * 60)

    """ Start the NiceGUI-based frontend (serves static build at /frontend)
        nicegui_app.run() si occupa di inizializzare Config, ModelCache e
        routing semantico una sola volta.  """
    nicegui_app.run(7860)


if __name__ in {"__main__", "__mp_main__"}:
    main()
