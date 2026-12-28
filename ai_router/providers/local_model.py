"""Il piccolo modello che legge i prompt.

Trasforma un testo in un vettore di 768 numeri: testi con un significato simile danno
vettori vicini. Metà vengono dal risultato finale e metà da uno strato intermedio, più
attento alle parole. Occupa memoria solo mentre serve: si carica in circa mezzo secondo,
quando qualcuno apre la pagina, e si toglie dopo qualche minuto senza richieste.
"""
import time
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from ..core.on_demand import OnDemand
from ..core.paths import READER_DIR
from .onnx_session import open_session, open_tokenizer

OUTPUTS = ["last_hidden_state", "middle"]
PREFIX = "query: "  # il modello è stato addestrato con questa parola davanti a ogni testo
MAX_TOKENS = 128
HALF = MAX_TOKENS // 2  # se un testo è troppo lungo si tolgono i pezzi in mezzo: la domanda sta ai lati
PADDING = 1  # il pezzo <pad> del vocabolario
BATCH_SIZE = 16


class OnDemandModel:
    """Un solo thread alla volta usa il modello; gli altri aspettano il proprio turno."""

    def __init__(
        self,
        folder: Path = READER_DIR,
        idle_seconds: float = 300.0,
        threads: int = 2,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._parts = OnDemand(
            lambda: (open_session(folder / "model.onnx", threads), open_tokenizer(folder / "tokenizer.json")),
            "Modello che legge i prompt", idle_seconds, clock, sleep,
        )

    @property
    def state(self) -> str:
        return self._parts.state

    def touch(self) -> None:
        """Rimanda lo scaricamento: qualcuno sta usando il programma."""
        self._parts.touch()

    def load(self) -> None:
        self._parts.load()

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        """Un vettore per testo."""
        with self._parts.use() as (session, tokenizer):
            rows = [tokenizer.encode(PREFIX + text).ids for text in texts]
            rows = [ids if len(ids) <= MAX_TOKENS else ids[:HALF] + ids[-HALF:] for ids in rows]
            # Insieme i testi di lunghezza simile: meno riempitivo, meno calcoli
            order = sorted(range(len(rows)), key=lambda index: len(rows[index]))
            parts = [
                _vectors(session, [rows[index] for index in order[start:start + BATCH_SIZE]])
                for start in range(0, len(order), BATCH_SIZE)
            ]
            return np.concatenate(parts)[np.argsort(order)]

    def count_tokens(self, text: str) -> int:
        with self._parts.use() as (_, tokenizer):
            return len(tokenizer.encode(text, add_special_tokens=False).ids)


def _vectors(session, rows: list[list[int]]) -> np.ndarray:
    width = max(len(ids) for ids in rows)
    ids = np.array([row + [PADDING] * (width - len(row)) for row in rows], dtype=np.int64)
    mask = (ids != PADDING).astype(np.int64)
    inputs = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
    weights = mask[..., None].astype(np.float32)
    halves = []
    for words in session.run(OUTPUTS, inputs):
        means = (words * weights).sum(axis=1) / weights.sum(axis=1)
        halves.append(means / np.linalg.norm(means, axis=1, keepdims=True))
    return np.concatenate(halves, axis=1)
