"""Quanto è bravo ogni modello nelle singole competenze: scrivere, ragionare, programmare...

Ogni competenza è la media delle fonti elencate in `tasks.json`: indici di Artificial Analysis
("index/...") e classifiche di Arena. Le fonti usano scale diverse, quindi prima si riportano
tutte a quella dell'indice generale, con la stessa media e la stessa dispersione sui modelli che
hanno in comune.
"""
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

import numpy as np

from .models import GENERAL_INDEX, CatalogModel
from .ratings import Ratings

INDEX = "index"  # le fonti "index/..." sono di Artificial Analysis, le altre di Arena
USUAL_BOARD = "text/overall"

LEVELS = ("minimal", "low", "medium", "high", "xhigh", "max", "persistent")
MAKER_PREFIX = re.compile(r"^(?:tencent|amazon)\s+")
RELEASE_DATE = re.compile(r"-(\d{4})(\d{4})\b")  # Arena: 20261214, Artificial Analysis: 1214

# Di molti modelli Arena vota un solo livello di ragionamento. Per gli altri si parte da quello
# e si aggiunge una parte della distanza nell'indice generale: poca per i testi, dove
# ragionare di più cambia poco, molta per codice e lavori lunghi
LEVEL_SLOPE = {"text": 0.35, "facts": 0.35, "agent": 0.8, "web": 0.8}
FEW_VOTES = 500  # con pochi voti conta di più il giudizio complessivo
FEWEST_SHARED = 8  # sotto, le due scale non si possono confrontare
NOT_RATED = 0.03  # chi non è ancora stato giudicato vale un po' meno del suo indice generale
LOWEST_MARK = 0.02
CLEARLY_ABOVE = 0.03


@dataclass(frozen=True, eq=False)
class SkillTable:
    """Una riga per modello e una colonna per competenza. 1 = il migliore in quella competenza."""

    names: tuple[str, ...]
    marks: np.ndarray
    strengths: tuple[tuple[str, ...], ...]  # per ogni modello, dove rende più del suo solito

    @classmethod
    def build(
        cls, models: Sequence[CatalogModel], boards: Ratings, skills: Mapping[str, Any]
    ) -> "SkillTable":
        reader = _Reader(models, boards)
        columns = []
        for skill in skills.values():
            marks = reader.average(skill["sources"])
            peak = marks.max()
            columns.append(np.clip(marks / peak, LOWEST_MARK, 1.0) if peak > 0 else np.ones_like(marks))
        names, table = tuple(skills), np.array(columns).T
        return cls(names, table, tuple(_strengths(names, marks) for marks in table))

    def ability(self, weights: Mapping[str, float]) -> np.ndarray:
        """Abilità di ogni modello in un lavoro che richiede queste competenze: 1 = il migliore."""
        marks = self.marks @ self._row(weights)
        return marks / marks.max()

    def talent(self, weights: Mapping[str, float]) -> np.ndarray:
        """Quanto ogni modello rende in questo lavoro più (o meno) che negli altri."""
        return self.marks @ self._row(weights) - self.marks.mean(axis=1)

    def _row(self, weights: Mapping[str, float]) -> np.ndarray:
        row = np.array([max(0.0, weights.get(name, 0.0)) for name in self.names])
        return row / row.sum() if row.sum() else np.full(len(row), 1 / len(row))


def _strengths(names: Sequence[str], marks: np.ndarray) -> tuple[str, ...]:
    above = marks - marks.mean()
    order = np.argsort(-above, kind="stable")
    return tuple(names[number] for number in order if above[number] >= CLEARLY_ABOVE)


def read_name(name: str) -> tuple[str, str]:
    """'Claude Opus 5.6 (High)' -> ('claudeopus56', 'high'): uguale in tutte le fonti."""
    notes = " ".join(re.findall(r"\(([^)]*)\)", name)).lower()
    level = "none" if "non-reasoning" in notes else ""
    for option in LEVELS:
        if re.search(rf"\b{option}\b", notes):
            level = option
    plain = re.sub(r"\([^)]*\)", "", name).lower().replace(" preview", "")
    plain = RELEASE_DATE.sub(r" \2", MAKER_PREFIX.sub("", plain))
    return re.sub(r"[^a-z0-9]", "", plain), level


class _Reader:
    """Riporta ogni fonte alla scala dell'indice generale."""

    def __init__(self, models: Sequence[CatalogModel], boards: Ratings):
        self._models = models
        self._boards = boards
        self._names = [read_name(model.name) for model in models]
        values = self._index(GENERAL_INDEX)
        peak = np.nan_to_num(values, nan=0.0).max()
        self._general = np.nan_to_num(values, nan=0.0) / peak if peak > 0 else np.ones_like(values)
        self._boards_read: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    def average(self, sources: Mapping[str, float]) -> np.ndarray:
        total = np.zeros(len(self._models))
        weights = np.zeros(len(self._models))
        for source, weight in sources.items():
            marks = self._read(source)
            is_known = ~np.isnan(marks)
            total[is_known] += weight * marks[is_known]
            weights[is_known] += weight
        is_rated = weights > 0
        average = self._general - NOT_RATED
        average[is_rated] = total[is_rated] / weights[is_rated]
        return average

    def _read(self, source: str) -> np.ndarray:
        kind, name = source.split("/")
        if kind == INDEX:
            values = self._index(name)
            return self._rescale(values, ~np.isnan(values))
        marks, votes = self._read_board(source)
        if kind == "text" and source != USUAL_BOARD:
            usual, _ = self._read_board(USUAL_BOARD)
            trust = votes / (votes + FEW_VOTES)
            leaning = usual + (marks - usual) * trust
            marks = np.where(np.isnan(usual), marks, leaning)
        return marks

    def _index(self, name: str) -> np.ndarray:
        return np.array([model.indices.get(name, np.nan) for model in self._models], dtype=float)

    def _rescale(self, values: np.ndarray, shared: np.ndarray) -> np.ndarray:
        """Stessa media e stessa dispersione dell'indice generale, sui modelli in comune."""
        if shared.sum() < FEWEST_SHARED or values[shared].std() == 0:
            return np.full(len(values), np.nan)
        general = self._general[shared]
        distance = (values - values[shared].mean()) / values[shared].std()
        return general.mean() + distance * general.std()

    def _read_board(self, board: str) -> tuple[np.ndarray, np.ndarray]:
        """Voto di ogni modello del catalogo, stimato se Arena ne ha giudicato un altro livello."""
        if board in self._boards_read:
            return self._boards_read[board]
        rated: dict[str, dict[str, tuple[float, int]]] = {}
        for name, rating in self._boards.ratings.get(board, {}).items():
            family, level = read_name(name)
            rated.setdefault(family, {})[level] = (rating.score, rating.votes)

        count = len(self._models)
        scores, votes, anchors = np.full(count, np.nan), np.zeros(count), np.full(count, np.nan)
        for number, (family, _) in enumerate(self._names):
            found = self._nearest_level(number, rated.get(family, {}))
            if found:
                (scores[number], votes[number]), anchors[number] = found
        marks = self._rescale(scores, anchors == self._general)
        marks += LEVEL_SLOPE[board.split("/")[0]] * (self._general - anchors)
        self._boards_read[board] = marks, votes
        return marks, votes

    def _nearest_level(
        self, number: int, rated: Mapping[str, tuple[float, int]]
    ) -> Optional[tuple[tuple[float, int], float]]:
        """Il voto da usare e l'indice generale del livello a cui si riferisce."""
        if not rated:
            return None
        family, level = self._names[number]
        own = self._general[number]
        if level in rated:
            return rated[level], own
        if set(rated) == {""}:
            return rated[""], own  # Arena non dice con quale livello l'ha provato
        others = [
            (abs(self._general[other] - own), rated[other_level], self._general[other])
            for other, (other_family, other_level) in enumerate(self._names)
            if other_family == family and other_level in rated
        ]
        if others:
            _, rating, anchor = min(others, key=lambda item: item[0])
            return rating, anchor
        return max(rated.values()), own
