"""Il modello linguistico che sceglie la parola giusta in base alla frase.

È mmBERT-small (42 milioni di parametri più il vocabolario), ridotto a italiano e inglese. Legge la
frase nei due sensi con una parola nascosta e dice quanto è probabile ogni alternativa. Non genera
testo. Occupa memoria solo mentre serve, come il modello che legge i prompt.
"""
import time
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from ..core.on_demand import OnDemand
from ..core.paths import SPELLER_DIR
from ..domain.spelling import Question
from .onnx_session import open_session, open_tokenizer

# Una frase che inizia con «scrivi» è rara nei testi, normale in una richiesta
CONTEXT = {"it": "Richiesta: ", "en": "Request: "}
WINDOW = 120  # caratteri letti prima e dopo la parola: bastano a capire il contesto
ROWS_PER_RUN = 24


class WordJudge:
    def __init__(
        self,
        folder: Path = SPELLER_DIR,
        idle_seconds: float = 300.0,
        threads: int = 2,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._parts = OnDemand(lambda: self._open(folder, threads), "Correttore", idle_seconds, clock, sleep)

    @property
    def state(self) -> str:
        return self._parts.state

    def touch(self) -> None:
        self._parts.touch()

    def load(self) -> None:
        self._parts.load()

    def __call__(self, questions: Sequence[Question], language: str) -> list[list[float]]:
        """Per ogni domanda, il logaritmo della probabilità di ciascuna alternativa."""
        with self._parts.use() as (session, tokenizer, mask):
            rows: dict[tuple[tuple[int, ...], int], int] = {}
            plans = [
                [self._steps(tokenizer, mask, question, option, language, rows) for option in question.options]
                for question in questions
            ]
            wanted = sorted({step for plan in plans for steps in plan for step in steps})
            values = self._probabilities(session, list(rows), wanted)
        return [[sum(values[step] for step in steps) for steps in plan] for plan in plans]

    @staticmethod
    def _steps(tokenizer, mask: int, question: Question, option: str, language: str, rows: dict) -> list[tuple[int, int]]:
        """Regola della catena: ogni pezzo della parola si valuta conoscendo solo i pezzi prima di lui."""
        before = CONTEXT[language] + _tail(question.before)
        encoded = tokenizer.encode(before + option + _head(question.after))
        start, end = len(before), len(before) + len(option)
        span = [index for index, (a, b) in enumerate(encoded.offsets) if a < end and b > max(a, start)]
        steps = []
        for place, position in enumerate(span):
            hidden = set(span[place:])
            row = tuple(mask if index in hidden else piece for index, piece in enumerate(encoded.ids))
            steps.append((rows.setdefault((row, position), len(rows)), encoded.ids[position]))
        return steps

    @staticmethod
    def _probabilities(session, rows: list, wanted: list[tuple[int, int]]) -> dict[tuple[int, int], float]:
        found = {}
        for start in range(0, len(rows), ROWS_PER_RUN):
            part = rows[start:start + ROWS_PER_RUN]
            width = max(len(row) for row, _ in part)
            pieces = np.zeros((len(part), width), np.int64)
            attention = np.zeros_like(pieces)
            for index, (row, _) in enumerate(part):
                pieces[index, :len(row)] = row
                attention[index, :len(row)] = 1
            places = np.array([[index, position] for index, (_, position) in enumerate(part)], np.int64)
            table = session.run(None, {"input_ids": pieces, "attention_mask": attention, "positions": places})[0]
            for row, piece in wanted:
                if start <= row < start + len(part):
                    found[row, piece] = float(table[row - start, piece])
        return found

    @staticmethod
    def _open(folder: Path, threads: int) -> tuple:
        session = open_session(folder / "model.onnx", threads)
        tokenizer = open_tokenizer(folder / "tokenizer.json")
        return session, tokenizer, tokenizer.token_to_id("<mask>")


def _tail(text: str) -> str:
    return text if len(text) <= WINDOW else text[-WINDOW:].partition(" ")[2]


def _head(text: str) -> str:
    return text if len(text) <= WINDOW else text[:WINDOW].rpartition(" ")[0]
