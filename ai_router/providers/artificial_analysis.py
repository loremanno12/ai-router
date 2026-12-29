"""Adapter Artificial Analysis: paginazione, timeout, backoff e cache locale."""
import logging
import math
import re
import time
from dataclasses import replace
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any, Callable, Mapping, Optional

import requests

from ..core.errors import CatalogError
from ..core.storage import read_json, write_json
from ..domain.models import GENERAL_INDEX, Catalog, CatalogModel

logger = logging.getLogger(__name__)

SOURCE_NAME = "Artificial Analysis"
SOURCE_URL = "https://artificialanalysis.ai/"

# Nome usato nel programma -> campo dell'API
INDEX_FIELDS = {
    GENERAL_INDEX: "artificial_analysis_intelligence_index",
    "engineering": "artificial_analysis_engineering_index",
    "strategy_and_ops": "artificial_analysis_strategy_and_ops_index",
    "finance_and_accounting": "artificial_analysis_finance_and_accounting_index",
    "economics": "artificial_analysis_economics_index",
    "legal": "artificial_analysis_legal_index",
    "healthcare_and_medical": "artificial_analysis_healthcare_and_medical_index",
}

# Una nota tecnica di Artificial Analysis che nel nome non aiuta chi legge
NAME_NOTE = re.compile(r",?\s*Default Fallback\b")

MAX_PAGES = 20

# Attesa prima di riprovare dopo un errore. Senza rete la richiesta non arriva e non
# consuma la quota giornaliera, quindi si riprova presto
RETRY_SECONDS = {"network_error": 15, "service_error": 60}
DEFAULT_RETRY_SECONDS = 600
PATIENCE_SECONDS = 1.0  # quanto si aspettano i primi dati: il prompt migliorato non ne ha bisogno

def _number(value: Any) -> Optional[float]:
    """Numero finito e non negativo, altrimenti None (nell'API null = non misurato)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value >= 0 else None


def parse_model(item: Mapping[str, Any]) -> Optional[CatalogModel]:
    """Converte una voce dell'API; None se mancano dati indispensabili alle stime."""
    evaluations = item.get("evaluations") or {}
    pricing = item.get("pricing") or {}
    performance = item.get("performance_v3") or {}

    indices = {}
    for name, api_field in INDEX_FIELDS.items():
        value = _number(evaluations.get(api_field))
        if value is not None:
            indices[name] = value

    price_input = _number(pricing.get("price_1m_input_tokens"))
    price_output = _number(pricing.get("price_1m_output_tokens"))
    speed = _number(performance.get("mean_output_tokens_per_second"))
    first_answer = _number(performance.get("mean_time_to_first_answer_token_seconds"))
    first_token = _number(performance.get("mean_time_to_first_token_seconds"))
    if first_token is None:
        first_token = first_answer

    if not item.get("name") or GENERAL_INDEX not in indices or not speed:
        return None
    if price_input is None or price_output is None or first_answer is None or first_token is None:
        return None

    return CatalogModel(
        id=str(item.get("id") or item.get("slug") or item["name"]),
        slug=str(item.get("slug") or ""),
        name=NAME_NOTE.sub("", str(item["name"])).replace("()", "").strip(),
        creator=str((item.get("model_creator") or {}).get("name") or "?"),
        indices=indices,
        price_input=price_input,
        price_output=price_output,
        tokens_per_second=speed,
        first_token_seconds=first_token,
        first_answer_seconds=first_answer,
    )


def build_catalog(payload: Mapping[str, Any], stale: bool = False) -> Catalog:
    items = payload.get("data")
    if not isinstance(items, list):
        raise CatalogError("invalid_response", "Risposta di Artificial Analysis non riconosciuta")
    parsed = [parse_model(item) for item in items if isinstance(item, Mapping)]
    models = tuple(model for model in parsed if model is not None)
    if not models:
        raise CatalogError("empty_catalog", "Nessun modello con dati completi")
    return Catalog(
        models=models,
        index_version=_number(payload.get("intelligence_index_version")),
        fetched_at=float(payload.get("fetched_at") or 0.0),
        skipped=len(parsed) - len(models),
        stale=stale,
    )

def _in_background(work: Callable[[], None]) -> None:
    Thread(target=work, name="catalog-refresh", daemon=True).start()


class ArtificialAnalysis:
    """Dà il catalogo: memoria, poi copia su disco, poi API.

    La rete la usa un altro thread. Se i dati ci sono ma sono vecchi si usano subito; se non ce n'è
    nessuno si aspetta un secondo e poi si risponde «starting»: chi chiede riprova quando arrivano.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        cache_path: Path,
        ttl_hours: float = 24.0,
        timeout: int = 20,
        get: Callable[..., requests.Response] = requests.get,
        clock: Callable[[], float] = time.time,
        run_later: Callable[[Callable[[], None]], None] = _in_background,
    ):
        self._api_key = api_key
        self._url = f"{base_url}/language/models/free"
        self._cache_path = cache_path
        self._ttl_seconds = ttl_hours * 3600
        self._timeout = timeout
        self._get = get
        self._clock = clock
        self._run_later = run_later
        self._lock = Lock()
        self._refreshing = Lock()
        self._settled = Event()  # nessuno scaricamento in corso
        self._settled.set()
        self._catalog: Optional[Catalog] = None
        self._last_error: Optional[CatalogError] = None
        self._retry_at = 0.0

    def get(self) -> Catalog:
        """Restituisce il catalogo o solleva CatalogError se non ce n'è nessuno."""
        with self._lock:
            if self._catalog is None:
                self._catalog = self._read_cache()
            catalog = self._catalog
        if (catalog is None or not self._is_fresh(catalog)) and self._clock() >= self._retry_at:
            self._refresh_later()
        if catalog is not None:
            return catalog
        has_answer = self._settled.wait(PATIENCE_SECONDS)
        if self._catalog is not None:
            return self._catalog
        error = self._last_error
        if not has_answer or error is None:
            raise CatalogError("starting", "I dati dei modelli stanno arrivando")
        # Eccezione nuova ogni volta: rilanciare la stessa ne allunga il traceback all'infinito
        raise CatalogError(error.code, error.message)

    def status(self) -> dict[str, Any]:
        """Stato per l'interfaccia, senza toccare la rete."""
        catalog = self._catalog
        is_arriving = catalog is None and not self._settled.is_set()  # l'errore è di un tentativo passato
        error = None if is_arriving else self._last_error
        return {
            "available": catalog is not None,
            "error_code": error.code if error else None,
            "models": len(catalog.models) if catalog else 0,
            "fetched_at": catalog.fetched_at_iso if catalog else None,
            "stale": catalog.stale if catalog else False,
        }

    def _is_fresh(self, catalog: Catalog) -> bool:
        return 0 <= self._clock() - catalog.fetched_at < self._ttl_seconds

    def _refresh_later(self) -> None:
        if not self._refreshing.acquire(blocking=False):
            return  # un aggiornamento è già in corso
        self._settled.clear()

        def work() -> None:
            try:
                self._refresh()
            finally:
                self._settled.set()
                self._refreshing.release()

        self._run_later(work)

    def _refresh(self) -> None:
        try:
            payload = self._download()
            try:
                self._catalog = build_catalog(payload)
            except (ValueError, TypeError, AttributeError, OverflowError) as error:
                raise CatalogError("invalid_response", "Dati del catalogo non validi") from error
        except CatalogError as error:
            logger.warning("Artificial Analysis: %s", error.message)
            self._last_error = error
            wait = RETRY_SECONDS.get(error.code, DEFAULT_RETRY_SECONDS)
            self._retry_at = max(self._retry_at, self._clock() + wait)
            if self._catalog is not None and not self._catalog.stale:
                # Meglio dati di ieri che nessun consiglio: l'interfaccia lo segnala
                self._catalog = replace(self._catalog, stale=True)
            return
        self._last_error = None
        self._retry_at = 0.0
        self._write_cache(payload)
        logger.info(
            "Artificial Analysis: %d modelli utilizzabili, %d esclusi per dati mancanti",
            len(self._catalog.models),
            self._catalog.skipped,
        )

    def _download(self) -> dict[str, Any]:
        if not self._api_key:
            raise CatalogError("missing_api_key", "Manca ARTIFICIAL_ANALYSIS_API_KEY nel file .env")
        items: list[Any] = []
        version = None
        for page in range(1, MAX_PAGES + 1):
            body = self._request_page(page)
            data = body.get("data")
            if not isinstance(data, list):
                raise CatalogError("invalid_response", "Risposta di Artificial Analysis non riconosciuta")
            items.extend(data)
            version = body.get("intelligence_index_version", version)
            pagination = body.get("pagination") or {}
            if not isinstance(pagination, Mapping):
                raise CatalogError("invalid_response", "Paginazione del catalogo non valida")
            if not pagination.get("has_more"):
                break
        return {
            "source": SOURCE_URL,
            "fetched_at": self._clock(),
            "intelligence_index_version": version,
            "data": items,
        }

    def _request_page(self, page: int) -> dict[str, Any]:
        try:
            response = self._get(
                self._url,
                params={"page": page},
                headers={"x-api-key": self._api_key},
                timeout=self._timeout,
                allow_redirects=False,  # la chiave non deve seguire un reindirizzamento
            )
        except requests.RequestException as error:
            raise CatalogError(
                "network_error", f"Artificial Analysis non raggiungibile ({type(error).__name__})"
            ) from error

        if response.status_code in (401, 403):
            raise CatalogError("invalid_api_key", "Chiave di Artificial Analysis non valida")
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isascii() and retry_after.isdigit() and len(retry_after) <= 10:
                self._retry_at = self._clock() + int(retry_after)
            raise CatalogError("rate_limited", "Richieste giornaliere ad Artificial Analysis esaurite")
        if response.status_code != 200:
            raise CatalogError(
                "service_error", f"Artificial Analysis ha risposto HTTP {response.status_code}"
            )
        try:
            body = response.json()
        except ValueError as error:
            raise CatalogError("invalid_response", "Risposta non in formato JSON") from error
        if not isinstance(body, dict):
            raise CatalogError("invalid_response", "Risposta di Artificial Analysis non riconosciuta")
        return body

    def _read_cache(self) -> Optional[Catalog]:
        try:
            payload = read_json(self._cache_path)
            return build_catalog(payload)
        except FileNotFoundError:
            return None
        except (OSError, ValueError, AttributeError, TypeError, CatalogError) as error:
            logger.warning("Copia locale del catalogo illeggibile, la riscarico: %s", error)
            return None

    def _write_cache(self, payload: Mapping[str, Any]) -> None:
        try:
            write_json(self._cache_path, payload)
        except OSError as error:
            logger.warning("Impossibile salvare la copia locale del catalogo: %s", error)
