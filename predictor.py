"""Predizione del modello AI per un dato prompt."""
import logging
from pathlib import Path
from typing import Any, Dict, Optional

from cache import ModelCache, FileHashCache
from config import Config
from ollama_service import validate_prompt, improve_prompt_with_ollama
from metrics import Timer, MetricsCollector
from embedder import Embedder
from similarity import compute_similarity_ranking, normalize_scores
from rules import RulesEngine
from preprocessor import preprocess_prompt

logger = logging.getLogger(__name__)

TOP_K_RANKING = 3
LOG_PROMPT_PREVIEW_CHARS = 50

_file_hash_cache = FileHashCache()

_embedder: Optional[Embedder] = None
_rules_engine: Optional[RulesEngine] = None
metrics_collector: Optional[MetricsCollector] = None
model_cache: Optional[ModelCache] = None


class RoutingEngine:
    """Motore di routing con dipendenze iniettate per testabilita'.

    Incapsula la logica di routing (embedding -> similarity -> boosting ->
    normalizzazione) separandola da validazione, cache e serializzazione.
    """

    def __init__(self, embedder: Embedder, rules_engine: RulesEngine) -> None:
        self.embedder = embedder
        self.rules = rules_engine

    def route(self, prompt: str, models_path: Path = Path("models.json")) -> Dict[str, Any]:
        prompt_embedding = self.embedder.get_prompt_embedding(prompt)
        model_embeddings = self.embedder.get_model_embeddings(models_path)
        similarity_ranking = compute_similarity_ranking(
            prompt_embedding, model_embeddings, top_k=None
        )
        boosted_ranking, reasons = self.rules.apply_boosts(prompt, similarity_ranking)
        normalized = normalize_scores(boosted_ranking)

        top_model = boosted_ranking[0][0]
        # Usa lo score grezzo (similarità coseno) del miglior modello, non quello normalizzato
        # Questo evita il falso 100% quando il best candidate ha solo 43% di similarità relativa
        top_raw_score = next((score for model, score in boosted_ranking if model == top_model), 0.0)
        confidence = top_raw_score

        ranking = [
            {"model": model, "score": round(score, 3)}
            for model, score in boosted_ranking[:TOP_K_RANKING]
        ]
        all_probabilities = {
            model: round(score, 4) for model, score in normalized.items()
        }

        return {
            "success": True,
            "error": None,
            "recommended_model": top_model,
            "predicted_model": top_model,
            "confidence": confidence,
            "reasons": reasons,
            "ranking": ranking,
            "all_probabilities": all_probabilities,
        }


def initialize_semantic_routing(config: Config, model_cache: Optional[ModelCache] = None) -> None:
    global _embedder, _rules_engine

    shared_model = None
    if model_cache is not None:
        shared_model = model_cache.get_embedding_model(
            config.EMBEDDING_MODEL, device=config.EMBEDDING_DEVICE
        )
    _embedder = Embedder(
        model_name=config.EMBEDDING_MODEL,
        device=config.EMBEDDING_DEVICE,
        cache_dir=config.MODEL_DIR,
        shared_model=shared_model,
    )
    _rules_engine = RulesEngine(rules_path=Path("rules.json"))
    _embedder.warmup(models_path=Path("models.json"))
    logger.info("Semantic routing inizializzato")


def _get_routing_engine() -> Optional[RoutingEngine]:
    if _embedder is None or _rules_engine is None:
        return None
    return RoutingEngine(_embedder, _rules_engine)


def predict_with_pipeline(
    prompt: str,
    config: Config,
    model_cache: ModelCache,
    preproc_mode: str = "off",
    use_improver: bool = False
) -> Dict[str, Any]:
    timing: Dict[str, float] = {}
    result: Dict[str, Any] = {
        "success": False,
        "original_prompt": prompt,
        "preprocessed_prompt": None,
        "improved_prompt": None,
        "initial_routing": None,
        "final_routing": None,
        "routing_changed": False,
        "timing": timing,
        "error": None,
    }

    try:
        with Timer("Pre-processing") as t_preproc:
            cleaned_for_embedding, display_text = preprocess_prompt(prompt, mode=preproc_mode)
            logger.info("[Step 1] Pre-processing (%s): %d -> %d chars", preproc_mode, len(prompt), len(cleaned_for_embedding))
            result["preprocessed_prompt"] = display_text
        timing["preprocessing"] = t_preproc.elapsed

        with Timer("Routing iniziale") as t_routing1:
            initial_result = predict_model(cleaned_for_embedding, config, model_cache)
            if not initial_result.get("success"):
                result["error"] = "Routing iniziale fallito"
                return result
            target_model = initial_result.get("recommended_model")
            logger.info("[Step 2] Routing iniziale: %s (conf=%.2f)", target_model, initial_result.get("confidence", 0))
            result["initial_routing"] = initial_result
        timing["routing_initial"] = t_routing1.elapsed

        improved_prompt = None
        if use_improver:
            with Timer("Ollama improvement") as t_ollama:
                ollama_result = improve_prompt_with_ollama(
                    prompt=display_text,
                    config=config,
                    target_model=target_model,
                )
                if ollama_result.get("success"):
                    improved_prompt = ollama_result.get("improved_prompt")
                    logger.info("[Step 3] Ollama improvement: %d -> %d chars", len(display_text), len(improved_prompt or ""))
                    result["improved_prompt"] = improved_prompt
                else:
                    logger.warning("[Step 3] Ollama improvement fallito")
            timing["ollama_improvement"] = t_ollama.elapsed

        if improved_prompt:
            with Timer("Routing finale") as t_routing2:
                final_result = predict_model(improved_prompt, config, model_cache)
                if final_result.get("success"):
                    final_model = final_result.get("recommended_model")
                    logger.info("[Step 4] Routing finale: %s (conf=%.2f)", final_model, final_result.get("confidence", 0))
                    if final_model != target_model:
                        logger.warning("Routing cambiato: %s -> %s", target_model, final_model)
                        result["routing_changed"] = True
                    result["final_routing"] = final_result
                else:
                    logger.error("Routing finale fallito")
                    result["final_routing"] = initial_result
            timing["routing_final"] = t_routing2.elapsed
        else:
            result["final_routing"] = initial_result

        result["success"] = True
        total_time = sum(timing.values())
        timing["total"] = total_time
        logger.info("Pipeline completata in %.2fs", total_time)
        return result

    except Exception:
        logger.exception("Errore pipeline")
        result["error"] = "Errore interno durante l'elaborazione della pipeline"
        return result


def predict_model(
    prompt: str, config: Config, model_cache: ModelCache
) -> Dict[str, Any]:
    is_valid, error_msg = validate_prompt(prompt)
    if not is_valid:
        logger.warning("Prompt non valido: %s", error_msg)
        return {
            "success": False,
            "error": error_msg,
            "recommended_model": None,
            "confidence": None,
        }

    models_hash = _file_hash_cache.get("models.json")
    rules_hash = _file_hash_cache.get("rules.json")
    cache_key = f"{prompt}:{models_hash}:{rules_hash}"
    cached_result = model_cache.prediction_cache.get(cache_key)
    if cached_result is not None:
        if metrics_collector:
            metrics_collector.record_prediction(
                0.0, is_cache_hit=True,
                confidence=cached_result.get("confidence", 0.0),
                threshold=config.CONFIDENCE_THRESHOLD,
            )
        return cached_result

    engine = _get_routing_engine()
    if engine is None:
        error_msg = "Sistema di routing semantico non inizializzato"
        logger.error(error_msg)
        return {
            "success": False,
            "error": error_msg,
            "recommended_model": None,
            "confidence": None,
        }

    try:
        with Timer("Predizione semantica") as timer:
            logger.info("Routing semantico per: %s...", prompt[:LOG_PROMPT_PREVIEW_CHARS])
            result = engine.route(prompt, Path("models.json"))

        if metrics_collector:
            metrics_collector.record_prediction(
                timer.elapsed, is_cache_hit=False,
                confidence=result.get("confidence", 0.0),
                threshold=config.CONFIDENCE_THRESHOLD,
            )

        model_cache.prediction_cache.set(cache_key, result)
        return result

    except Exception:
        logger.exception("Errore durante la predizione semantica")
        if metrics_collector:
            metrics_collector.record_prediction(0.0, had_error=True)
        return {
            "success": False,
            "error": "Errore interno durante la predizione",
            "recommended_model": None,
            "predicted_model": None,
            "confidence": None,
        }
