"""Impostazioni di AI Router.

Ogni valore arriva da una variabile d'ambiente oppure, nello sviluppo locale, da `.env` nella
radice del progetto (vedi `.env.example`). Le variabili d'ambiente hanno la precedenza.
Con Docker Compose `.env` è letto da Compose e non viene copiato nell'immagine.
"""
import logging
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, TypeVar
from urllib.parse import urlsplit

from dotenv import load_dotenv

from .paths import BASE_DIR

Number = TypeVar("Number", int, float)
TRUE_VALUES = {"1", "true", "yes", "on", "si", "sì"}

logger = logging.getLogger(__name__)


def _text(name: str, default: str) -> str:
    return (os.getenv(name) or default).strip()


def _flag(name: str, default: bool) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    return raw in TRUE_VALUES if raw else default


def _names(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """Un elenco separato da virgole, nell'ordine in cui è scritto e senza ripetizioni."""
    found = (item.strip() for item in (os.getenv(name) or "").split(","))
    return tuple(dict.fromkeys(filter(None, found))) or default


def _number(name: str, default: Number, low: Optional[float] = None, high: Optional[float] = None) -> Number:
    """Un numero dello stesso tipo del default, tenuto nei limiti."""
    raw = (os.getenv(name) or "").strip()
    value = default
    if raw:
        try:
            value = type(default)(raw)
            if not math.isfinite(value):
                raise ValueError("non finito")
        except (ValueError, OverflowError):
            value = default
            logger.warning("Configurazione non valida per %s: uso il valore predefinito", name)
    if low is not None:
        value = max(low, value)
    if high is not None:
        value = min(high, value)
    return type(default)(value)


def _check_address(address: str, service: str) -> None:
    """Una chiave viaggia solo su HTTPS; senza cifratura sono ammessi i programmi su questo computer."""
    try:
        parts = urlsplit(address)
        _ = parts.port  # la lettura valida anche la porta opzionale
    except ValueError:
        raise ValueError(f"Indirizzo di {service} non valido") from None
    if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError(f"Indirizzo di {service} non valido")
    is_local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
    if parts.scheme != "https" and not (is_local and parts.scheme == "http"):
        raise ValueError(f"L'indirizzo di {service} richiede HTTPS")


@dataclass(frozen=True)
class Config:
    demo: bool = False

    # Artificial Analysis. La chiave non compare mai nei log
    aa_api_key: str = field(default="", repr=False)
    aa_base_url: str = "https://artificialanalysis.ai/api/v2"
    aa_cache_hours: float = 24.0
    aa_timeout: int = 20
    arena_refresh_days: float = 7.0  # 0 = usa sempre le classifiche distribuite con il programma
    data_dir: Path = BASE_DIR / "data"

    # Groq scrive il prompt migliorato: i modelli si provano in ordine, il successivo quando uno ha
    # finito le richieste. Senza chiave il prompt lo compone il programma, e non esce dal computer
    groq_api_key: str = field(default="", repr=False)
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_models: tuple[str, ...] = ("qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b")
    groq_timeout: int = 10

    # I due piccoli modelli locali: uno legge i prompt, l'altro ne corregge i refusi
    model_idle_minutes: float = 5.0
    cpu_threads: int = 2
    confidence_threshold: float = 0.3
    top_models: int = 5

    # Server
    host: str = "127.0.0.1"
    port: int = 7860
    api_token: str = field(default="", repr=False)
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        """Le configurazioni create in codice devono essere utilizzabili anche senza dotenv."""
        integers = (self.port, self.aa_timeout, self.groq_timeout, self.cpu_threads, self.top_models)
        if any(type(value) is not int for value in integers):
            raise ValueError("Porta, timeout e conteggi richiedono valori interi")
        if not self.host.strip() or not 1 <= self.port <= 65535:
            raise ValueError("Indirizzo o porta del server non validi")
        limits = (
            (self.cpu_threads, 1, None), (self.top_models, 1, 10), (self.aa_timeout, 1, None),
            (self.groq_timeout, 1, 60), (self.aa_cache_hours, 1, None), (self.arena_refresh_days, 0, None),
            (self.model_idle_minutes, 0.1, None), (self.confidence_threshold, 0, 1),
        )
        for value, low, high in limits:
            if not math.isfinite(value) or value < low or (high is not None and value > high):
                raise ValueError("Limite numerico di configurazione non valido")
        _check_address(self.aa_base_url, "Artificial Analysis")
        _check_address(self.groq_base_url, "Groq")

    @classmethod
    def from_env(cls, demo: bool = False, env_file: Path = BASE_DIR / ".env") -> "Config":
        # utf-8-sig: alcuni editor di Windows aggiungono un segno invisibile a inizio file,
        # che altrimenti finirebbe nel nome della prima variabile
        load_dotenv(env_file, encoding="utf-8-sig")
        level = _text("LOG_LEVEL", cls.log_level).upper()
        return cls(
            demo=demo or _flag("AI_ROUTER_DEMO", cls.demo),
            aa_api_key=_text("ARTIFICIAL_ANALYSIS_API_KEY", ""),
            aa_base_url=_text("ARTIFICIAL_ANALYSIS_BASE_URL", cls.aa_base_url).rstrip("/"),
            aa_cache_hours=_number("ARTIFICIAL_ANALYSIS_CACHE_HOURS", cls.aa_cache_hours, low=1.0),
            aa_timeout=_number("ARTIFICIAL_ANALYSIS_TIMEOUT", cls.aa_timeout, low=1),
            arena_refresh_days=_number("ARENA_REFRESH_DAYS", cls.arena_refresh_days, low=0.0),
            data_dir=BASE_DIR / _text("DATA_DIR", "data"),
            groq_api_key=_text("GROQ_API_KEY", ""),
            groq_base_url=_text("GROQ_BASE_URL", cls.groq_base_url).rstrip("/"),
            groq_models=_names("GROQ_MODELS", cls.groq_models),
            groq_timeout=_number("GROQ_TIMEOUT", cls.groq_timeout, low=1, high=60),
            model_idle_minutes=_number("MODEL_IDLE_MINUTES", cls.model_idle_minutes, low=0.1),
            cpu_threads=_number("CPU_THREADS", cls.cpu_threads, low=1),
            confidence_threshold=_number(
                "CONFIDENCE_THRESHOLD", cls.confidence_threshold, low=0.0, high=1.0
            ),
            top_models=_number("TOP_N_PREDICTIONS", cls.top_models, low=1, high=10),
            host=_text("SERVER_HOST", cls.host),
            port=_number("SERVER_PORT", cls.port, low=1, high=65535),
            api_token=_text("AI_ROUTER_TOKEN", ""),
            log_level=level if isinstance(logging.getLevelName(level), int) else "INFO",
        )
