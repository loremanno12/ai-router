"""Scelta del modello: il più bravo in quel lavoro, entro una spesa e un'attesa ragionevoli.

Per ogni modello del catalogo:

1. abilità: i suoi voti nelle competenze che la richiesta mette alla prova (vedi `skills.py`),
   in rapporto al migliore (1.0 = il migliore);
2. token: risposta attesa più il ragionamento tipico di quel modello, che cresce con la
   difficoltà;
3. costo e tempo: ricavati da quei token con prezzi e velocità del modello.

Il punteggio parte dall'abilità (oltre quella necessaria vale un po' meno, "surplus") e premia
chi in questo lavoro rende più che negli altri ("talent"), con un correttivo limitato a
"max_specialty". Poi toglie qualcosa quando:

- l'abilità è sotto quella necessaria ("shortfall");
- il costo supera quello giusto per una richiesta così difficile e così lunga ("overspending");
- l'attesa supera quella che si sopporta volentieri ("waiting").

Un piccolo peso al costo ("thrift") decide tra modelli simili; sotto "free_usd" le differenze
non contano. Soglie e pesi stanno in `tasks.json`: la spesa giusta, l'attesa e l'abilità
necessaria crescono dalla richiesta più facile alla più difficile. In più "economy" non propone
mai un modello più caro di "balanced", e "quality" mai uno meno capace. Quando è raggiungibile,
la soglia mostrata è vincolante. Il primo non può essere battuto su tutti e tre gli assi.
"""
import math
from dataclasses import dataclass, replace
from typing import Any, Collection, Mapping, Optional, Sequence

from .features import round_estimate
from .models import CatalogModel
from .request import TaskAnalysis
from .skills import SkillTable

MILLION = 1_000_000
TYPICAL_DIFFICULTY = 0.5  # quella a cui si riferiscono i tempi misurati da Artificial Analysis
MOST_NEEDED = 0.96  # oltre, a volte, nessun modello sarebbe abbastanza capace

CAUTION_WEIGHT = 1.5

# Quanto sono morbidi i limiti: abilità, ordini di grandezza del costo, raddoppi dell'attesa
SOFT_ABILITY = 0.015
SOFT_COST = 0.08
SOFT_WAIT = 0.25


@dataclass(frozen=True)
class Candidate:
    model: CatalogModel
    ability: float
    talent: float  # quanto rende in questo lavoro più (o meno) che negli altri
    strengths: tuple[str, ...]
    reasoning_tokens: int
    answer_tokens: int
    input_tokens: int
    cost_usd: float
    seconds: float
    score: float = 0.0

    @property
    def output_tokens(self) -> int:
        return self.reasoning_tokens + self.answer_tokens

    def to_point(self) -> dict[str, Any]:
        """Quanto basta per mettere il modello sulla mappa."""
        return {
            "id": self.model.id,
            "model": self.model.name,
            "creator": self.model.creator,
            "ability": round(self.ability * 100),
            "cost_usd": self.cost_usd,
            "seconds": round(self.seconds, 1),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.to_point(),
            "tokens": {
                "input": self.input_tokens,
                "reasoning": self.reasoning_tokens,
                "answer": self.answer_tokens,
                "output": self.output_tokens,
            },
            "score": round(self.score, 3),
        }


@dataclass(frozen=True)
class Recommendation:
    ranking: tuple[Candidate, ...]
    considered: tuple[Candidate, ...]  # tutti, dal più adatto al meno adatto
    most_capable: Candidate
    needed_ability: float

    @property
    def best(self) -> Candidate:
        return self.ranking[0]

    @property
    def is_capable(self) -> bool:
        return self.best in self.capable

    @property
    def capable(self) -> tuple[Candidate, ...]:
        """Chi ha l'abilità necessaria, arrotondata come la vede chi legge."""
        needed = round(self.needed_ability * 100)
        return tuple(c for c in self.considered if round(c.ability * 100) >= needed)


def _between(ends: Sequence[float], share: float) -> float:
    return ends[0] + (ends[1] - ends[0]) * share


def _excess(value: float, softness: float) -> float:
    """Quanto `value` supera lo zero, con un passaggio graduale invece di uno scalino."""
    ratio = value / softness
    return value if ratio > 30 else softness * math.log1p(math.exp(ratio))


def _demand(analysis: TaskAnalysis) -> float:
    """Da 0 a 1, quanto vale la pena di spendere e aspettare: di più se un errore costa caro."""
    return min(1.0, analysis.difficulty + CAUTION_WEIGHT * analysis.caution)


def needed_ability(analysis: TaskAnalysis, priority: Mapping[str, Any]) -> float:
    """Quanto deve essere capace il modello: cresce con la difficoltà e dove si rischia di più."""
    return min(MOST_NEEDED, _between(priority["needed_ability"], analysis.difficulty) + analysis.caution)


def estimate_all(
    models: Sequence[CatalogModel],
    table: SkillTable,
    weights: Mapping[str, float],
    rules: Mapping[str, Any],
    input_tokens: int,
    answer_tokens: int,
    difficulty: float = TYPICAL_DIFFICULTY,
) -> list[Candidate]:
    """Abilità, token, costo e tempo di ogni modello per una richiesta."""
    effort = 2 ** (rules["reasoning_growth"] * (difficulty - TYPICAL_DIFFICULTY))
    abilities, talents = table.ability(weights).tolist(), table.talent(weights).tolist()
    candidates = []
    for number, model in enumerate(models):
        reasoning = round_estimate(model.typical_reasoning_tokens * effort)
        output = reasoning + answer_tokens
        candidates.append(
            Candidate(
                model=model,
                ability=abilities[number],
                talent=talents[number],
                strengths=table.strengths[number],
                reasoning_tokens=reasoning,
                answer_tokens=answer_tokens,
                input_tokens=input_tokens,
                cost_usd=(input_tokens * model.price_input + output * model.price_output) / MILLION,
                seconds=model.latency_seconds + output / model.tokens_per_second,
            )
        )
    return candidates


def _score(
    candidate: Candidate, analysis: TaskAnalysis, priority: Mapping[str, Any], rules: Mapping[str, Any]
) -> float:
    free = rules["free_usd"]
    length = (candidate.answer_tokens / rules["usual_answer_tokens"]) ** rules["longer_answer"]
    demand = _demand(analysis)
    # Livelli di spesa per difficoltà crescente (facile, eventualmente media, difficile).
    budgets = priority["budget_usd"]
    position = demand * (len(budgets) - 1)
    lower = min(int(position), len(budgets) - 2)
    budget = budgets[lower] * (budgets[lower + 1] / budgets[lower]) ** (position - lower) * length
    patience = (
        _between(priority["wait_seconds"], demand)
        + candidate.answer_tokens / rules["reading_speed"]
    )
    cost = candidate.cost_usd + free
    needed = needed_ability(analysis, priority)
    cap = rules["max_specialty"]
    specialty = cap * math.tanh(priority["talent"] * candidate.talent / cap) if cap else 0.0
    spare = max(0.0, candidate.ability - needed)
    missing = _excess(needed - candidate.ability, SOFT_ABILITY)
    overspent = _excess(math.log10(cost / (budget + free)), SOFT_COST)
    late = _excess(math.log2(candidate.seconds / patience), SOFT_WAIT)
    return (
        candidate.ability
        - (1 - rules["surplus"]) * spare
        + specialty
        - rules["shortfall"] * missing
        - rules["overspending"] * overspent
        - rules["waiting"] * late
        - priority["thrift"] * math.log10(cost / free)
    )


def _dominates(other: Candidate, chosen: Candidate) -> bool:
    """Almeno altrettanto bravo, economico e veloce, e migliore per almeno un aspetto."""
    return (
        other.ability >= chosen.ability
        and other.cost_usd <= chosen.cost_usd
        and other.seconds <= chosen.seconds
        and (
            other.ability > chosen.ability
            or other.cost_usd < chosen.cost_usd
            or other.seconds < chosen.seconds
        )
    )


def _winner(
    ranked: Sequence[Candidate], needed: float, priority: str, balanced: Optional[Candidate]
) -> Candidate:
    """Applica i vincoli espliciti prima di confrontare punteggi vicini."""
    eligible = ranked
    if balanced is not None:
        if priority == "economy":
            eligible = [c for c in ranked if c.cost_usd <= balanced.cost_usd]
        elif priority == "quality":
            eligible = [c for c in ranked if c.ability >= balanced.ability]
    threshold = round(needed * 100)
    first = next((c for c in eligible if round(c.ability * 100) >= threshold), eligible[0])
    # Uno specialista non può vincere se esiste un'alternativa migliore sotto ogni aspetto.
    # Una sola passata basta: chi domina un sostituto domina anche il precedente.
    for candidate in eligible:
        if _dominates(candidate, first):
            first = candidate
    return first


def _one_per_model(candidates: Sequence[Candidate], count: int) -> tuple[Candidate, ...]:
    """Dello stesso modello si propone solo il livello di ragionamento più adatto."""
    chosen: list[Candidate] = []
    seen: set[tuple[str, str]] = set()
    for candidate in candidates:
        family = (candidate.model.creator, candidate.model.family)
        if family not in seen and len(chosen) < count:
            seen.add(family)
            chosen.append(candidate)
    return tuple(chosen)


def recommend(
    models: Sequence[CatalogModel],
    table: SkillTable,
    analysis: TaskAnalysis,
    priority: str,
    data: Mapping[str, Any],
    creators: Collection[str] = (),
    top_n: int = 3,
) -> Optional[Recommendation]:
    """Classifica i modelli. None se i fornitori scelti non hanno modelli nel catalogo."""
    rules, priorities = data["choice"], data["priorities"]
    allowed = [
        candidate
        for candidate in estimate_all(
            models,
            table,
            analysis.skills,
            rules,
            analysis.input_tokens,
            analysis.answer_tokens,
            analysis.difficulty,
        )
        if not creators or candidate.model.creator in creators
    ]
    if not allowed:
        return None

    def ranked_for(name: str) -> list[Candidate]:
        ranked = [replace(c, score=_score(c, analysis, priorities[name], rules)) for c in allowed]
        return sorted(ranked, key=lambda c: (-c.score, c.cost_usd, c.seconds, c.model.name, c.model.id))

    balanced = None
    if priority != "balanced":
        balanced = _winner(
            ranked_for("balanced"), needed_ability(analysis, priorities["balanced"]), "balanced", None
        )
    needed = needed_ability(analysis, priorities[priority])
    ranked = ranked_for(priority)
    best = _winner(ranked, needed, priority, balanced)
    candidates = [best, *(candidate for candidate in ranked if candidate is not best)]

    return Recommendation(
        ranking=_one_per_model(candidates, top_n),
        considered=tuple(candidates),
        most_capable=max(candidates, key=lambda candidate: (candidate.ability, -candidate.cost_usd)),
        needed_ability=needed,
    )
