"""Modalità prova: modelli e prezzi inventati.

Serve a vedere il programma senza la chiave di Artificial Analysis. L'interfaccia avvisa
sempre che i dati non sono veri.
"""
import time
from typing import Any

from ..domain.models import Catalog
from ..domain.ratings import Rating
from .arena import BOARDS, Boards
from .artificial_analysis import INDEX_FIELDS, build_catalog

# nome, fornitore, indice generale, indice Engineering, prezzo in, prezzo out,
# token/s, primo token (s), primo token di risposta (s)
MODELS: list[tuple[Any, ...]] = [
    ("Atlante 5 (Max)", "Fornitore Alfa", 60, 62, 5.0, 25.0, 100, 2.0, 120.0),
    ("Atlante 5 (Low)", "Fornitore Alfa", 54, 55, 5.0, 25.0, 100, 2.0, 5.0),
    # Ragionamento non trasmesso: il primo token arriva già a ragionamento finito
    ("Bussola 3 (High)", "Fornitore Beta", 56, 58, 8.0, 40.0, 50, 90.0, 90.0),
    ("Cometa 2 (High)", "Fornitore Gamma", 48, 47, 1.5, 7.5, 200, 1.5, 16.0),
    ("Cometa 2 (Medium)", "Fornitore Gamma", 38, 37, 1.5, 7.5, 200, 1.5, 8.0),
    ("Cometa 2 (Minimal)", "Fornitore Gamma", 20, 19, 1.5, 7.5, 200, 1.5, 2.5),
    ("Delfino Flash (Max)", "Fornitore Delta", 39, 41, 0.3, 1.2, 210, 1.5, 31.0),
    ("Eco Mini (Max)", "Fornitore Epsilon", 34, 33, 0.07, 0.35, 280, 1.0, 13.0),
    ("Eco Mini (High)", "Fornitore Epsilon", 31, 30, 0.07, 0.35, 280, 1.0, 6.0),
    ("Farfalla Nano", "Fornitore Epsilon", 9, 8, 0.02, 0.1, 150, 0.6, 0.6),
    ("Gabbiano Open", "Fornitore Zeta", 12, None, 0.0, 0.0, 90, 1.0, 1.0),
    # Dati incompleti: vanno esclusi dai consigli
    ("Iride Preview", "Fornitore Zeta", 45, 44, None, None, 100, 1.0, 10.0),
    ("Lince 1", "Fornitore Beta", None, None, 1.0, 2.0, 100, 1.0, 1.0),
]

# Le classifiche in cui ogni modello inventato rende più del solito
STRONG_BOARDS = {
    "Atlante 5": ("text/coding", "agent/code", "web/overall"),
    "Bussola 3": ("text/creative", "text/writing", "text/law"),
    "Cometa 2": ("text/business", "agent/work", "text/long"),
    "Delfino Flash": ("text/math", "text/science", "text/hard"),
    "Eco Mini": ("facts/overall", "text/instructions", "text/languages"),
    "Farfalla Nano": ("agent/chat",),
    "Gabbiano Open": ("text/medicine",),
}
EXTRA_SCORE = 60

# Modelli di immagini e video: nome, fornitore, punteggio
MEDIA_MODELS = [
    ("Pennello 4", "Fornitore Alfa", 1410),
    ("Pennello 4 Mini", "Fornitore Alfa", 1370),
    ("Obiettivo 2", "Fornitore Gamma", 1380),
    ("Cavalletto 3", "Fornitore Eta", 1330),  # solo immagini e video: non ha modelli di testo
    ("Tavolozza Open", "Fornitore Zeta", 1290),
]


def model_entry(row: tuple[Any, ...]) -> dict[str, Any]:
    """Una voce nella forma documentata dall'API di Artificial Analysis."""
    name, creator, general, engineering, price_in, price_out, speed, first_token, first_answer = row
    slug = name.lower().replace(" ", "-").replace("(", "").replace(")", "")
    # Gli indici di settore, inventati anche loro, seguono quello generale
    values = dict.fromkeys(INDEX_FIELDS, None if general is None else general + 5)
    values |= {"intelligence": general, "engineering": engineering}
    return {
        "id": f"id-{slug}",
        "name": name,
        "slug": slug,
        "model_creator": {"id": f"id-{creator}", "name": creator},
        "evaluations": {INDEX_FIELDS[index]: value for index, value in values.items()},
        "pricing": {"price_1m_input_tokens": price_in, "price_1m_output_tokens": price_out},
        "performance_v3": {
            "mean_output_tokens_per_second": speed,
            "mean_time_to_first_token_seconds": first_token,
            "mean_time_to_first_answer_token_seconds": first_answer,
        },
    }


class DemoCatalog:
    """Stessa interfaccia di ArtificialAnalysis, senza rete."""

    def __init__(self) -> None:
        self._catalog = build_catalog(
            {"data": [model_entry(row) for row in MODELS], "fetched_at": time.time()}
        )

    def get(self) -> Catalog:
        return self._catalog

    def status(self) -> dict[str, Any]:
        return {
            "available": True,
            "error_code": None,
            "models": len(self._catalog.models),
            "fetched_at": self._catalog.fetched_at_iso,
            "stale": False,
        }


class DemoArena:
    """Stessa interfaccia di Arena, con voti inventati."""

    def __init__(self) -> None:
        ratings = {board: _demo_ratings(board) for board in BOARDS}
        self._boards = Boards(ratings, published="2026-12-01", fetched_at=time.time())

    def get(self) -> Boards:
        return self._boards


def _demo_ratings(board: str) -> dict[str, Rating]:
    if board.startswith(("image/", "video/")):
        return {name: Rating(score, 5000, creator) for name, creator, score in MEDIA_MODELS}
    ratings = {}
    for name, creator, general, *_ in MODELS:
        if general is not None:
            family = name.split(" (")[0]
            extra = EXTRA_SCORE if board in STRONG_BOARDS.get(family, ()) else 0
            ratings[name] = Rating(1200 + 5 * general + extra, 3000, creator)
    return ratings
