"""Adapter Arena: snapshot pubblicato, aggiornamenti periodici e recupero dagli errori."""
import logging
import math
import time
from datetime import date
from pathlib import Path
from threading import Lock, Thread
from typing import Any, Callable, Mapping, Optional

import requests

from ..core.paths import RESOURCES
from ..core.storage import read_json, write_json
from ..domain.ratings import Rating, Ratings

logger = logging.getLogger(__name__)

SOURCE_NAME = "Arena"
SOURCE_URL = "https://arena.ai/leaderboard"

SNAPSHOT_FILE = RESOURCES / "arena.json"
ROWS_URL = "https://datasets-server.huggingface.co/filter"
DATASET = "lmarena-ai/leaderboard-dataset"
PAGE_ROWS = 100  # il massimo per richiesta
DEEPEST_RANK = 200  # oltre ci sono solo modelli vecchi
FEWEST_MODELS = 20  # una classifica più corta è un errore di chi la pubblica
RETRY_SECONDS = 6 * 3600
PAGE_ATTEMPTS = 4  # una tabella che nessuno legge da un po' va prima ricaricata da Hugging Face
PAUSE_SECONDS = 10

# Nome usato nel programma -> tabella, categoria e colonna del punteggio
BOARDS = {
    "text/overall": ("text_style_control", "overall", "rating"),
    "text/creative": ("text_style_control", "creative_writing", "rating"),
    "text/writing": ("text_style_control", "industry_writing_and_literature_and_language", "rating"),
    "text/instructions": ("text_style_control", "instruction_following", "rating"),
    "text/hard": ("text_style_control", "hard_prompts", "rating"),
    "text/coding": ("text_style_control", "coding", "rating"),
    "text/math": ("text_style_control", "math", "rating"),
    "text/science": ("text_style_control", "industry_life_and_physical_and_social_science", "rating"),
    "text/business": (
        "text_style_control", "industry_business_and_management_and_financial_operations", "rating",
    ),
    "text/law": ("text_style_control", "industry_legal_and_government", "rating"),
    "text/medicine": ("text_style_control", "industry_medicine_and_healthcare", "rating"),
    "text/languages": ("text_style_control", "non_english", "rating"),
    "text/long": ("text_style_control", "longer_query", "rating"),
    "facts/overall": ("text_factuality", "overall", "rating"),
    "agent/chat": ("agent_capability", "chat", "index_score"),
    "agent/code": ("agent_capability", "code", "index_score"),
    "agent/work": ("agent_capability", "work", "index_score"),
    "web/overall": ("webdev", "overall", "rating"),
    "image/overall": ("text_to_image", "overall", "rating"),
    "image/photo": ("text_to_image", "photorealistic", "rating"),
    "image/art": ("text_to_image", "art", "rating"),
    "image/cartoon": ("text_to_image", "cartoon", "rating"),
    "image/graphics": ("text_to_image", "commercial_design", "rating"),
    "image/portrait": ("text_to_image", "portraits", "rating"),
    "image/text": ("text_to_image", "text_rendering", "rating"),
    "image/3d": ("text_to_image", "3d_modeling", "rating"),
    "image/edit": ("image_edit", "overall", "rating"),
    "video/overall": ("text_to_video", "overall", "rating"),
}

class Boards(Ratings):
    """Converte il formato della fonte nel contratto Ratings del dominio."""
    @classmethod
    def parse(cls, payload: Mapping[str, Any]) -> "Boards":
        ratings = {
            board: {name: Rating(*row) for name, row in payload["boards"][board].items()}
            for board in BOARDS
        }
        shortest = min(ratings, key=lambda board: len(ratings[board]))
        if len(ratings[shortest]) < FEWEST_MODELS:
            raise ValueError(f"la classifica {shortest} ha solo {len(ratings[shortest])} modelli")
        for board, scores in ratings.items():
            if any(
                not isinstance(name, str) or not isinstance(row.maker, str)
                or not isinstance(row.votes, int) or row.votes < 0
                or not math.isfinite(row.score) or abs(row.score) > 100_000
                for name, row in scores.items()
            ):
                raise ValueError(f"valori non validi per {board}")
        published = date.fromisoformat(payload["published"]).isoformat()
        dates = {
            name: date.fromisoformat(value).isoformat()
            for name, value in payload.get("dates", {}).items() if name in ratings
        }
        fetched_at = float(payload["fetched_at"])
        if not math.isfinite(fetched_at):
            raise ValueError("data di aggiornamento non valida")
        return cls(ratings, published, fetched_at, dates)

def _in_background(work: Callable[[], None]) -> None:
    Thread(target=work, name="arena-refresh", daemon=True).start()


class Arena:
    """Dà sempre delle classifiche: le più recenti che ci sono, mentre un thread le aggiorna."""

    def __init__(
        self,
        cache_path: Path,
        refresh_days: float = 7.0,
        timeout: int = 40,
        get: Callable[..., requests.Response] = requests.get,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        run_later: Callable[[Callable[[], None]], None] = _in_background,
    ):
        self._cache_path = cache_path
        self._refresh_seconds = refresh_days * 86_400  # 0 = non aggiornare mai
        self._timeout = timeout
        self._get = get
        self._clock = clock
        self._sleep = sleep
        self._run_later = run_later
        self._lock = Lock()
        self._refreshing = Lock()
        self._boards: Optional[Boards] = None
        self._retry_at = 0.0

    def get(self) -> Boards:
        with self._lock:
            if self._boards is None:
                self._boards = self._read_newest()
            boards = self._boards
        now = self._clock()
        is_old = now - boards.fetched_at >= self._refresh_seconds > 0
        if is_old and now >= self._retry_at and self._refreshing.acquire(blocking=False):
            self._run_later(self._refresh)
        return boards

    def _read_newest(self) -> Boards:
        snapshot = Boards.parse(read_json(SNAPSHOT_FILE))
        try:
            saved = Boards.parse(read_json(self._cache_path))
        except FileNotFoundError:
            return snapshot
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
            logger.warning("Copia locale delle classifiche illeggibile: %s", error)
            return snapshot
        return max(saved, snapshot, key=lambda boards: boards.fetched_at)

    def _refresh(self) -> None:
        try:
            payload = self.download()
            self._boards = Boards.parse(payload)
            write_json(self._cache_path, payload)
            logger.info("Arena: classifiche del %s", self._boards.published)
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as error:
            # Quelle che ci sono vanno ancora bene: si riprova più tardi
            self._retry_at = self._clock() + RETRY_SECONDS
            logger.warning("Classifiche di Arena non aggiornate: %s", error)
        finally:
            self._refreshing.release()

    def download(self) -> dict[str, Any]:
        """Tutte le classifiche, nella forma di `arena.json`."""
        boards, dates = {}, {}
        for board, (table, category, score) in BOARDS.items():
            rows = self._download_board(table, category)
            boards[board] = {
                row["model_name"]: [
                    round(row[score]), int(row.get("vote_count") or 0), row.get("organization") or "",
                ]
                for row in rows
            }
            dates[board] = max(row["leaderboard_publish_date"] for row in rows)[:10]
        return {
            "source": SOURCE_URL,
            "license": "CC BY 4.0",
            "published": max(dates.values()),
            "dates": dates,
            "fetched_at": round(self._clock()),
            "boards": boards,
        }

    def _download_board(self, table: str, category: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        # Piccolo margine per gli ex aequo. Evita cicli se il servizio ripete una pagina.
        for _ in range(DEEPEST_RANK // PAGE_ROWS + 2):
            page = self._download_page(
                {
                    "dataset": DATASET,
                    "config": table,
                    "split": "latest",
                    "where": f"\"category\"='{category}' AND \"rank\"<={DEEPEST_RANK}",
                    "orderby": '"model_name"',  # un ordine stabile, altrimenti le pagine si mescolano
                    "offset": len(rows),
                    "length": PAGE_ROWS,
                }
            )
            rows += [item["row"] for item in page["rows"]]
            if len(rows) >= page["num_rows_total"]:
                return rows
            if not page["rows"]:
                break
        raise ValueError(f"classifica incompleta: {table}/{category}")

    def _download_page(self, params: Mapping[str, Any]) -> dict[str, Any]:
        for attempt in range(1, PAGE_ATTEMPTS):
            try:
                return self._request_page(params)
            except requests.RequestException:
                self._sleep(PAUSE_SECONDS * attempt)
        return self._request_page(params)

    def _request_page(self, params: Mapping[str, Any]) -> dict[str, Any]:
        response = self._get(ROWS_URL, params=params, timeout=self._timeout)
        response.raise_for_status()
        return response.json()
