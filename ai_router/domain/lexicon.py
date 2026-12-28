"""Vocabolario italiano e inglese: quali parole esistono, quanto sono usate, quali si somigliano."""
from pathlib import Path
from typing import NamedTuple

import numpy as np

from ..core.paths import SPELLER_DIR

STEPS_PER_ZIPF = 25  # come sono salvate le frequenze nel file


class Neighbour(NamedTuple):
    word: str
    distance: int
    zipf: float


def plain(word: str) -> str:
    return word.lower().replace("\u2019", "'")


def damerau(left: str, right: str, limit: int = 99) -> int:
    """Lettere da cambiare, aggiungere, togliere o scambiare tra vicine. Oltre `limit` si ferma."""
    if abs(len(left) - len(right)) > limit:
        return limit + 1
    start = 0
    shortest = min(len(left), len(right))
    while start < shortest and left[start] == right[start]:
        start += 1
    end = 0
    while end < shortest - start and left[-1 - end] == right[-1 - end]:
        end += 1
    left, right = left[start:len(left) - end], right[start:len(right) - end]
    before: list[int] = []
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            cost = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a != b))
            if i > 1 and j > 1 and a == right[j - 2] and left[i - 2] == b:
                cost = min(cost, before[j - 2] + 1)
            current.append(cost)
        if min(current) > limit:
            return limit + 1
        before, previous = previous, current
    return previous[-1]


def _letter_bits() -> np.ndarray:
    """Un bit per lettera: due parole vicine hanno quasi le stesse lettere."""
    table = np.zeros(256, np.uint32)
    for byte in range(256):
        if 97 <= byte <= 122:
            table[byte] = 1 << (byte - 97)
        elif byte != 10:
            table[byte] = 1 << (26 + byte % 6)
    return table


class Lexicon:
    """Un solo blocco di testo ordinato e qualche tabella: circa 10 MB per 450 mila parole."""

    def __init__(self, path: Path = SPELLER_DIR / "lexicon.npz") -> None:
        with np.load(path) as data:
            letters = data["words"]
            self._steps = {"it": data["it"], "en": data["en"]}
        self._text = letters.tobytes()
        ends = np.flatnonzero(letters == 10)
        self._starts = np.concatenate([[0], ends + 1]).astype(np.uint32)
        self._ends = np.concatenate([ends, [len(letters)]]).astype(np.uint32)
        self._lengths = (self._ends - self._starts).astype(np.int16)
        self._first = letters[self._starts]
        self._table = _letter_bits()
        self._bits = np.bitwise_or.reduceat(self._table[letters], self._starts)

    def __contains__(self, word: str) -> bool:
        return self._find(word) is not None

    def zipf(self, word: str, language: str) -> float:
        """Quanto è usata: 3 = una volta su un milione, 6 = una su mille, 0 = mai vista."""
        index = self._find(word)
        return self._zipf(index, language) if index is not None else 0.0

    def neighbours(self, word: str, language: str, limit: int, rarest: float) -> list[Neighbour]:
        """Parole con la stessa iniziale, a distanza al massimo `limit` e non più rare di `rarest`."""
        encoded = word.encode("utf-8")
        if not encoded:
            return []
        bits = np.bitwise_or.reduce(self._table[np.frombuffer(encoded, np.uint8)])
        near = self._first == encoded[0]
        near &= np.abs(self._lengths - len(encoded)) <= limit + 1
        near &= self._steps[language] >= (rarest + 1) * STEPS_PER_ZIPF
        found = []
        for index in np.flatnonzero(near):
            if int(self._bits[index] ^ bits).bit_count() > 2 * limit:
                continue
            option = self._word(index)
            distance = damerau(word, option, limit)
            if 0 < distance <= limit:
                found.append(Neighbour(option, distance, self._zipf(index, language)))
        return found

    def _zipf(self, index: int, language: str) -> float:
        steps = int(self._steps[language][index])
        return max(0.1, steps / STEPS_PER_ZIPF - 1) if steps else 0.0

    def _word(self, index: int) -> str:
        return self._text[self._starts[index]:self._ends[index]].decode("utf-8")

    def _find(self, word: str) -> int | None:
        target = word.encode("utf-8")
        low, high = 0, len(self._starts)
        while low < high:
            middle = (low + high) // 2
            if self._text[self._starts[middle]:self._ends[middle]] < target:
                low = middle + 1
            else:
                high = middle
        found = low < len(self._starts) and self._text[self._starts[low]:self._ends[low]] == target
        return low if found else None
