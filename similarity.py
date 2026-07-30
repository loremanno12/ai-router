"""Calcolo similarita' tra embedding per AI Router.

Funzione principale: compute_similarity_ranking
Input: prompt embedding + model embeddings
Output: lista ordinata [model_id, score]
"""
import logging
from typing import Dict, List, Tuple

import numpy as np

logger = logging.getLogger(__name__)


SIMILARITY_MIN = 0.0
SIMILARITY_MAX = 1.0
NORMALIZE_EPS = 1e-9


def compute_similarity_ranking(
    prompt_embedding: np.ndarray,
    model_embeddings: Dict[str, np.ndarray],
    top_k: int = None
) -> List[Tuple[str, float]]:
    """Ranking dei modelli basato su similarita' con il prompt (vettorizzato)."""
    if not model_embeddings:
        return []

    model_ids = list(model_embeddings.keys())
    matrix = np.array([model_embeddings[mid] for mid in model_ids])

    similarities = matrix @ prompt_embedding
    similarities = np.clip(similarities, SIMILARITY_MIN, SIMILARITY_MAX)

    ranking = [(model_ids[i], float(similarities[i])) for i in range(len(model_ids))]
    ranking.sort(key=lambda x: x[1], reverse=True)

    if top_k is not None:
        ranking = ranking[:top_k]

    logger.debug("Top model: %s (score=%.3f)", ranking[0][0], ranking[0][1])
    return ranking


def normalize_scores(scores: List[Tuple[str, float]]) -> Dict[str, float]:
    """Normalizza i punteggi in [0, 1] con min-max scaling.

    A differenza del softmax con temperatura bassa (che produce valori
    ingannevolmente alti anche quando la similarita' coseno assoluta e' bassa),
    il min-max preserva le differenze relative in modo trasparente.
    """
    if not scores:
        return {}

    values = np.array([s[1] for s in scores], dtype=np.float32)
    v_min, v_max = float(values.min()), float(values.max())

    if v_max - v_min < NORMALIZE_EPS:
        norm = np.full_like(values, 1.0 / len(values))
    else:
        norm = (values - v_min) / (v_max - v_min)

    return {
        model_id: float(norm_score)
        for (model_id, _), norm_score in zip(scores, norm)
    }
