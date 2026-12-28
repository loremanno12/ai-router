"""Il piccolo modello che legge i prompt.

Trasforma un testo in un vettore di 768 numeri: testi con un significato simile danno
vettori vicini. Metà vengono dal risultato finale e metà da uno strato intermedio, più
attento alle parole. Occupa memoria solo mentre serve: si carica in circa mezzo secondo,
quando qualcuno apre la pagina, e si toglie dopo qualche minuto senza richieste.
"""
import gc
import logging
import os
import threading
import time
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from ..core.paths import MODEL_DIR

OUTPUTS = ["last_hidden_state", "middle"]
PREFIX = "query: "  # il modello è stato addestrato con questa parola davanti a ogni testo
MAX_TOKENS = 128
HALF = MAX_TOKENS // 2  # se un testo è troppo lungo si tolgono i pezzi in mezzo: la domanda sta ai lati
PADDING = 1  # il pezzo <pad> del vocabolario
BATCH_SIZE = 16

logger = logging.getLogger(__name__)


class OnDemandModel:
    """Un solo thread alla volta usa il modello; gli altri aspettano il proprio turno."""

    def __init__(
        self,
        folder: Path = MODEL_DIR,
        idle_seconds: float = 300.0,
        threads: int = 2,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.idle_seconds = idle_seconds
        self.state = "asleep"  # poi "loading", "ready" oppure "error"
        self._folder = folder
        self._threads = threads
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.RLock()
        self._session = None
        self._tokenizer = None
        self._last_used = clock()

    def touch(self) -> None:
        """Rimanda lo scaricamento: qualcuno sta usando il programma."""
        with self._lock:
            self._last_used = self._clock()

    def load(self) -> None:
        with self._lock:
            self.touch()
            if self._session is not None:
                return
            self.state = "loading"
            started = time.perf_counter()
            try:
                self._session, self._tokenizer = self._open()
            except Exception:
                self.state = "error"
                raise
            self.touch()  # il tempo di caricamento non è inattività
            self.state = "ready"
            logger.info("Modello caricato in %.1f s", time.perf_counter() - started)
            threading.Thread(target=self._unload_when_idle, name="model-idle", daemon=True).start()

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        """Un vettore per testo."""
        with self._lock:
            self.load()
            rows = [self._tokenizer.encode(PREFIX + text).ids for text in texts]
            rows = [ids if len(ids) <= MAX_TOKENS else ids[:HALF] + ids[-HALF:] for ids in rows]
            # Insieme i testi di lunghezza simile: meno riempitivo, meno calcoli
            order = sorted(range(len(rows)), key=lambda index: len(rows[index]))
            parts = [
                self._run([rows[index] for index in order[start:start + BATCH_SIZE]])
                for start in range(0, len(order), BATCH_SIZE)
            ]
            self.touch()
            return np.concatenate(parts)[np.argsort(order)]

    def count_tokens(self, text: str) -> int:
        with self._lock:
            self.load()
            return len(self._tokenizer.encode(text, add_special_tokens=False).ids)

    def _open(self):
        weights = self._folder / "model.onnx"
        vocabulary = self._folder / "tokenizer.json"
        for required in (weights, vocabulary):
            if not required.is_file():
                raise FileNotFoundError(f"File del modello mancante: {required}")
        # ONNX legge questa scelta durante l’import: disabilitare dopo sarebbe troppo tardi.
        os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
        # Import qui: così il server si avvia subito e parte leggero
        import onnxruntime
        from tokenizers import Tokenizer

        onnxruntime.disable_telemetry_events()
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = self._threads
        # Niente riserve né copie dei pesi: un millisecondo in più a prompt, ma metà memoria,
        # che poi torna davvero libera
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        options.add_session_config_entry("session.disable_prepacking", "1")
        session = onnxruntime.InferenceSession(
            str(weights), options, providers=["CPUExecutionProvider"]
        )
        return session, Tokenizer.from_file(str(vocabulary))

    def _run(self, rows: list[list[int]]) -> np.ndarray:
        width = max(len(ids) for ids in rows)
        ids = np.array([row + [PADDING] * (width - len(row)) for row in rows], dtype=np.int64)
        mask = (ids != PADDING).astype(np.int64)
        inputs = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        weights = mask[..., None].astype(np.float32)
        halves = []
        for words in self._session.run(OUTPUTS, inputs):
            means = (words * weights).sum(axis=1) / weights.sum(axis=1)
            halves.append(means / np.linalg.norm(means, axis=1, keepdims=True))
        return np.concatenate(halves, axis=1)

    def _unload_when_idle(self) -> None:
        while True:
            self._sleep(max(0.01, self._last_used + self.idle_seconds - self._clock()))
            with self._lock:
                if self._clock() - self._last_used >= self.idle_seconds:
                    self._session = self._tokenizer = None
                    self.state = "asleep"
                    break
        gc.collect()
        logger.info("Modello tolto dalla memoria: nessuna richiesta da un po'")
