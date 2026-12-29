"""Proiezione dei risultati di dominio nel formato pubblico della SPA e dell'API."""
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

from ..core.errors import WriterError
from ..domain.certainty import Suggestion
from ..domain.deliverables import Wanted
from ..domain.improver import Improvement
from ..domain.request import TaskAnalysis
from ..domain.routing_policy import Candidate, Recommendation
from ..domain.spelling import Correction

WORTH_SAYING = 0.08  # la prudenza in più si spiega solo se si nota
SHOWN_SKILLS = 3
SHOWN_STRENGTHS = 2
WORTH_SHOWING = 0.12  # quota di una competenza nella richiesta
MUCH_CHEAPER = 1.5

class Presenter:
    def __init__(self, tasks: Mapping[str, Any]) -> None:
        self._tasks = tasks

    def analysis(self, analysis: TaskAnalysis, wanted: Optional[Wanted]) -> dict[str, Any]:
        shares = sorted(analysis.skills.items(), key=lambda item: -item[1])[:SHOWN_SKILLS]
        return {
            "task": analysis.task,
            "variant": analysis.variant,
            "kind": wanted.kind.id if wanted else None,
            "inside": wanted.inside.kind.id if wanted and wanted.inside else None,
            "label": dict(analysis.label if analysis.wanted or not wanted else wanted.kind.label),
            "confidence": round(analysis.confidence, 2),
            "uncertain": analysis.uncertain,
            "vague": analysis.vague,
            "level": analysis.level,
            "difficulty": round(analysis.difficulty, 2),
            "skills": [self._skill_label(name) for name, share in shares if share >= WORTH_SHOWING],
            "input_tokens": analysis.input_tokens,
            "answer_tokens": analysis.answer_tokens,
            "notes": [note for note in analysis.notes if note != "needs_image_model"],
        }

    def candidate(self, candidate: Candidate, analysis: TaskAnalysis) -> dict[str, Any]:
        """Con i punti di forza che contano: prima quelli utili a questa richiesta."""
        useful = [name for name in candidate.strengths if analysis.skills.get(name, 0.0) >= WORTH_SHOWING]
        strengths = [self._skill_label(name) for name in useful[:SHOWN_STRENGTHS]]
        return {**candidate.to_dict(), "strengths": strengths}

    def _skill_label(self, name: str) -> dict[str, str]:
        return dict(self._tasks["skills"][name]["label"])

def describe_improvement(
    improvement: Improvement, prompt: str, language: str, corrections: tuple[Correction, ...] = (),
    suggestions: tuple[Suggestion, ...] = (), is_finished: bool = False,
) -> dict[str, Any]:
    """`suggestions`: parole forse sbagliate, lasciate com'erano. `is_finished`: il testo è già un prompt
    scritto qui, magari ritoccato, e non serve riscriverlo.
    """
    return {
        "prompt": improvement.prompt,
        "added": improvement.added,
        "changed": not _is_same_text(improvement.prompt, prompt),
        "incomplete": improvement.is_incomplete,
        "finished": is_finished,
        "fields": [item.to_dict(language) for item in improvement.fields],
        "language": language,
        "corrections": [item.to_dict() for item in dict.fromkeys(corrections)],
        "suggestions": [item.to_dict() for item in suggestions],
    }


def _is_same_text(one: str, other: str) -> bool:
    """La sola maiuscola iniziale non è un miglioramento; quelle dei nomi sì."""
    one, other = one.strip(), other.strip()
    return one[:1].casefold() == other[:1].casefold() and one[1:] == other[1:]


def describe_writer(
    status: Mapping[str, Any], author: Optional[str] = None, problem: Optional[WriterError] = None
) -> dict[str, Any]:
    """Chi può scrivere i prompt. Per un prompt appena chiesto, anche chi lo ha scritto o che cosa lo impedisce."""
    retry_at = problem.retry_at if problem else status["retry_at"]
    return {
        "state": problem.code if problem else status["state"],
        "name": author,
        "service": status["service"],
        "models": status["models"],
        "retry_at": datetime.fromtimestamp(retry_at, timezone.utc).isoformat(timespec="seconds") if retry_at else None,
    }


def reasons(recommendation: Recommendation, analysis: TaskAnalysis) -> list[dict[str, Any]]:
    """Motivi della scelta come codici: il testo, nelle due lingue, sta nel frontend."""
    best, top = recommendation.best, recommendation.most_capable
    needed, capable = round(recommendation.needed_ability * 100), recommendation.capable
    if best in capable:
        numbers = {"needed": needed, "count": len(capable), "total": len(recommendation.considered)}
        reasons = [{"code": "capable", "params": numbers}]
    elif capable:
        reasons = [{"code": "limited_budget", "params": {"needed": needed}}]
    else:
        reasons = [{"code": "below_needed", "params": {"needed": needed}}]

    if analysis.caution >= WORTH_SAYING:
        reasons.append({"code": "caution", "params": {}})

    if best.model.id == top.model.id:
        return [*reasons, {"code": "most_capable", "params": {}}]
    is_best_for_price = not any(
        candidate.cost_usd <= best.cost_usd and candidate.ability > best.ability
        for candidate in recommendation.considered
    )
    times = _times(top.cost_usd, best.cost_usd)
    if times is not None:
        code = "best_for_price" if is_best_for_price else "cheaper"
        reasons.append({"code": code, "params": {"times": times, "model": top.model.name}})
    return reasons


def _times(dear: float, cheap: float) -> Optional[float]:
    """Quante volte costa di più, se la differenza si nota."""
    if cheap <= 0 or dear / cheap < MUCH_CHEAPER:
        return None
    ratio = dear / cheap
    return round(ratio) if ratio >= 10 else round(ratio, 1)
