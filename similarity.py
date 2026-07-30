"""
Calcolo similarità tra embedding per AI Router.

Funzione principale: compute_similarity_ranking
Input: prompt embedding + model embeddings
Output: lista ordinata [model_id, score]
"""
import logging
from typing import Dict, List, Tuple

import numpy as np

logger = logging.getLogger(__name__)


def cosine_similarity(vec1: np.ndarray, vec2: np.ndarray) -> float:
    """
    Calcola cosine similarity tra due vettori.

    Args:
        vec1: primo vettore (embedding_dim,)
        vec2: secondo vettore (embedding_dim,)

    Returns:
        similarity score in [0, 1]
    """
    # Normalizzazione già fatta in sentence-transformers, ma per sicurezza
    vec1_norm = vec1 / (np.linalg.norm(vec1) + 1e-9)
    vec2_norm = vec2 / (np.linalg.norm(vec2) + 1e-9)

    similarity = np.dot(vec1_norm, vec2_norm)

    # Clamp in [0, 1] per evitare numeri negativi per arrotondamenti
    return float(np.clip(similarity, 0.0, 1.0))


def compute_similarity_ranking(
    prompt_embedding: np.ndarray,
    model_embeddings: Dict[str, np.ndarray],
    top_k: int = None
) -> List[Tuple[str, float]]:
    """Ranking dei modelli basato su similarità con il prompt (vettorizzato)."""
    if not model_embeddings:
        return []
        
    model_ids = list(model_embeddings.keys())
    # Costruisci matrice (N_models, dim)
    matrix = np.array([model_embeddings[mid] for mid in model_ids])
    
    # Prodotto scalare vettorizzato (embeddings già normalizzati)
    similarities = matrix @ prompt_embedding
    
    # Clamp in [0, 1]
    similarities = np.clip(similarities, 0.0, 1.0)
    
    # Crea lista di tuple e ordina
    ranking = [(model_ids[i], float(similarities[i])) for i in range(len(model_ids))]
    ranking.sort(key=lambda x: x[1], reverse=True)

    if top_k is not None:
        ranking = ranking[:top_k]

    logger.debug(f"Top model: {ranking[0][0]} (score={ranking[0][1]:.3f})")
    return ranking


def normalize_scores(scores: List[Tuple[str, float]]) -> Dict[str, float]:
    """
    Normalizza i punteggi in [0, 1] con softmax-like scaling.

    Args:
        scores: lista [(model_id, score), ...]

    Returns:
        Dict {model_id: normalized_score}
    """
    if not scores:
        return {}

    values = np.array([s[1] for s in scores])
    
    # Temperatura bassa (es. 0.1) rende le differenze molto più marcate
    temp = 0.1
    exp_values = np.exp(values / temp)
    normalized = exp_values / np.sum(exp_values)

    return {
        model_id: float(norm_score)
        for (model_id, _), norm_score in zip(scores, normalized)
    }


def get_top_candidates(
    prompt_embedding: np.ndarray,
    model_embeddings: Dict[str, np.ndarray],
    top_n: int = 3
) -> List[Dict[str, any]]:
    """
    Ottiene i top N candidati con metadati.

    Args:
        prompt_embedding: embedding del prompt
        model_embeddings: embeddings dei modelli
        top_n: numero di candidati da restituire

    Returns:
        Lista [{model: str, score: float, rank: int}, ...]
    """
    ranking = compute_similarity_ranking(prompt_embedding, model_embeddings, top_k=top_n)

    candidates = []
    for rank, (model_id, score) in enumerate(ranking, start=1):
        candidates.append({
            "model": model_id,
            "score": round(score, 3),
            "rank": rank
        })

    return candidates
