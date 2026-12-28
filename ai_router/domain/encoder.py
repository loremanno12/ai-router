"""Porta del modello locale: il dominio non dipende da ONNX o dal suo ciclo di vita."""
from typing import Protocol, Sequence

import numpy as np


class TextEncoder(Protocol):
    def count_tokens(self, text: str) -> int: ...
    def encode(self, texts: Sequence[str]) -> np.ndarray: ...
