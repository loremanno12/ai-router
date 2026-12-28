"""Riconoscimento del compito e stima della richiesta usando un encoder iniettato."""
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

import numpy as np

from ..core.paths import RESOURCES
from ..core.storage import read_json
from .deliverables import Wanted
from .encoder import TextEncoder
from .features import (
    OFFLINE,
    OUTLINE_ONLY,
    Learned,
    _clamp,
    _measures,
    _read_signs,
    _request_only,
    _split,
    requested_length,
    round_estimate,
)
from .grammar import PROMPT
from .request import TaskAnalysis, TaskDefinition, TaskVariant
from .text import is_shouting

TASKS_FILE = RESOURCES / "tasks.json"

UNCLEAR = "unclear"  # "fallo meglio", "asdf": non si capisce che cosa serve


MIN_ANSWER_TOKENS = 20
MAX_ANSWER_TOKENS = 16_000

# Competenze richieste: le ipotesi improbabili non contano, quelle probabili contano di più
UNLIKELY = 0.08
SHARPNESS = 1.5
# Per un risultato riconosciuto contano le sue competenze più quelle dell'argomento: un report
# sul diabete chiede anche medicina
CLEAR_FIELD = 0.15
FIELD_WEIGHT = 0.4
# Quanto pesano i valori tipici di quel risultato: molto se la richiesta è breve, meno se è
# ricca di dettagli
TYPICAL_WEIGHT = (0.75, 0.35)
RICH_REQUEST_WORDS = 80


def load_tasks(path: Path = TASKS_FILE) -> dict[str, Any]:
    return read_json(path)


def _shares(weights: Mapping[str, float]) -> dict[str, float]:
    """Gli stessi pesi, ma con somma 1."""
    total = sum(weights.values())
    return {name: weight / total for name, weight in weights.items()}


def _mix(parts: Sequence[tuple[float, Mapping[str, float]]]) -> dict[str, float]:
    """Media pesata di più elenchi di competenze."""
    mixed: dict[str, float] = {}
    for weight, skills in parts:
        for name, share in skills.items():
            mixed[name] = mixed.get(name, 0.0) + weight * share
    return _shares(mixed)


def _wanted_label(wanted: Wanted) -> Mapping[str, str]:
    """ "Report di ricerca", oppure "Prompt · report di ricerca"."""
    label = wanted.kind.label
    if wanted.inside is None:
        return label
    inside = wanted.inside.kind.label
    return {lang: f"{label[lang]} · {inside[lang].lower()}" for lang in ("it", "en")}


class TaskAnalyzer:
    def __init__(
        self,
        data: Mapping[str, Any],
        model: TextEncoder,
        learned: Optional[Learned] = None,
        confidence_threshold: float = 0.3,
    ) -> None:
        self._model = model
        self._learned = learned
        self._confidence_threshold = confidence_threshold
        self._levels = data["levels"]
        self._web_chance = data["web_chance"]
        self._unclear_skills = _shares(data["unclear_skills"])
        self._signs = _read_signs(data["tasks"])
        self._tasks = [self._read_task(task) for task in data["tasks"]]
        self.signs = tuple(self._signs)
        self.labels = (
            *(f"{task.id}/{variant.id}" for task in self._tasks for variant in task.variants),
            UNCLEAR,
        )
        if learned and (learned.labels, learned.signs) != (self.labels, self.signs):
            raise ValueError("I tipi di lavoro sono cambiati: esegui python tools/train_tasks.py")

    @staticmethod
    def _read_task(task: Mapping[str, Any]) -> TaskDefinition:
        return TaskDefinition(
            id=task["id"],
            field=task.get("field"),
            caution=float(task.get("caution", 0.0)),
            note=task.get("note"),
            answer_max=float(task.get("answer_max", MAX_ANSWER_TOKENS)),
            variants=tuple(
                TaskVariant(
                    id=variant["id"],
                    label=variant.get("label", task["label"]),
                    skills=_shares(variant["skills"]),
                    answer_per_input=float(variant.get("answer_per_input", 0.0)),
                )
                for variant in task["variants"]
            ),
        )

    def count_tokens(self, text: str) -> int:
        # Il vocabolario ignora spazi e rientri, che nel codice pesano: si prende il maggiore
        return max(1, self._model.count_tokens(text), round(len(text) / 4))

    def numbers(self, prompt: str) -> np.ndarray:
        """Tutto ciò che si sa del prompt: significato, indizi e misure, in fila."""
        request = _request_only(prompt)
        chunks = _split(request.lower() if is_shouting(request) else request)
        shares = np.array([share for _, share in chunks], dtype=np.float32)
        vectors = self._model.encode([chunk for chunk, _ in chunks])
        signs = [
            any(pattern.search(request) for pattern in patterns) for patterns in self._signs.values()
        ]
        measures = _measures(prompt, self.count_tokens(prompt))
        return np.concatenate([np.einsum("i,ij->j", shares, vectors), signs, measures])

    def analyze(self, prompt: str, wanted: Optional[Wanted] = None) -> TaskAnalysis:
        by_label, difficulty, usual_answer = self._read(prompt)
        if wanted:
            return self._analyze_wanted(prompt, wanted, difficulty, usual_answer)
        by_task = self._by_task(by_label)
        task, confidence = max(by_task.items(), key=lambda item: item[1])
        variant = max(task.variants, key=lambda option: by_label[f"{task.id}/{option.id}"])
        vague = by_label[UNCLEAR] > confidence
        input_tokens = self.count_tokens(prompt)

        return TaskAnalysis(
            task=task.id,
            variant=variant.id,
            label=variant.label,
            skills=self._skills(by_label),
            confidence=confidence,
            uncertain=vague or confidence < self._confidence_threshold,
            vague=vague,
            difficulty=difficulty,
            level=self._level(difficulty),
            input_tokens=input_tokens,
            answer_tokens=self._estimate_answer(prompt, task, variant, input_tokens, usual_answer),
            caution=sum(chance * task.caution for task, chance in by_task.items()),
            notes=() if OFFLINE.search(prompt) else self._notes(task, by_task),
        )

    def _read(self, prompt: str) -> tuple[dict[str, float], float, float]:
        chances, difficulty, usual_answer = self._learned.read(self.numbers(prompt))
        return dict(zip(self.labels, chances.tolist(), strict=True)), difficulty, usual_answer

    def _by_task(self, by_label: Mapping[str, float]) -> dict[TaskDefinition, float]:
        return {
            task: sum(by_label[f"{task.id}/{variant.id}"] for variant in task.variants)
            for task in self._tasks
        }

    def _skills(self, by_label: Mapping[str, float]) -> dict[str, float]:
        """Le competenze che la richiesta mette alla prova, secondo i lavori più probabili."""
        likely = min(UNLIKELY, max(by_label.values()))
        parts = [(by_label[UNCLEAR], self._unclear_skills)]
        for task in self._tasks:
            for variant in task.variants:
                parts.append((by_label[f"{task.id}/{variant.id}"], variant.skills))
        return _mix([(chance**SHARPNESS, skills) for chance, skills in parts if chance >= likely])

    def _analyze_wanted(
        self, prompt: str, wanted: Wanted, difficulty: float, usual_answer: float
    ) -> TaskAnalysis:
        """Il risultato è chiaro: valgono i suoi valori tipici, corretti da ciò che si è letto."""
        kind = wanted.kind
        task = next(task for task in self._tasks if task.id == kind.task)
        variant = next(variant for variant in task.variants if variant.id == kind.variant)
        is_prompt = kind.id == PROMPT
        most, least = TYPICAL_WEIGHT
        richness = min(1.0, len(prompt.split()) / RICH_REQUEST_WORDS)
        typical = most if is_prompt else most + (least - most) * richness
        difficulty = _clamp(typical * kind.difficulty + (1 - typical) * difficulty)
        answer = kind.answer_tokens**typical * usual_answer ** (1 - typical)
        outline = not is_prompt and "parts" in kind.data and OUTLINE_ONLY.search(prompt)
        if outline:
            answer = min(answer, 500)
            difficulty = min(difficulty, 0.35)
        notes = ("needs_web",) if kind.needs_web else (task.note,) if task.note else ()
        if is_prompt or outline or OFFLINE.search(prompt):
            notes = ()
        input_tokens = self.count_tokens(prompt)
        skills, caution = self._field_skills(_shares(kind.skills) if kind.skills else variant.skills, wanted)

        return TaskAnalysis(
            task=task.id,
            variant=variant.id,
            label=_wanted_label(wanted),
            skills=skills,
            confidence=1.0,
            uncertain=False,
            vague=False,
            difficulty=difficulty,
            level=self._level(difficulty),
            input_tokens=input_tokens,
            # "Un prompt per un report di 10 pagine" è lungo quanto un prompt, non dieci pagine
            answer_tokens=self._estimate_answer("" if is_prompt else prompt, task, variant, input_tokens, answer),
            caution=max(task.caution, caution),
            notes=notes,
            wanted=wanted,
        )

    def _field_skills(
        self, skills: Mapping[str, float], wanted: Wanted
    ) -> tuple[Mapping[str, float], float]:
        """Aggiunge le competenze dell'argomento e dice quanta prudenza serve."""
        if wanted.inside:
            target = wanted.inside.kind
            # Il testo richiesto è un prompt, non la risposta. La competenza nel lavoro
            # descritto aiuta, ma resta secondaria rispetto alla precisione delle istruzioni.
            variant = next(
                v for task in self._tasks if task.id == target.task for v in task.variants if v.id == target.variant
            )
            target_skills = _shares(target.skills) if target.skills else variant.skills
            skills = _mix([(0.8, skills), (0.2, target_skills)])
        details = (wanted.inside or wanted).details.strip()
        if len(details) < 3 or wanted.kind.board:
            return skills, 0.0
        by_task = self._by_task(self._read(details)[0])
        fields = {
            task: chance for task, chance in by_task.items() if task.field and chance >= CLEAR_FIELD
        }
        parts = [(FIELD_WEIGHT * chance, {task.field: 1.0}) for task, chance in fields.items()]
        rest = 1 - sum(weight for weight, _ in parts)
        caution = sum(chance * task.caution for task, chance in fields.items())
        if wanted.kind.id == PROMPT:
            caution *= 0.5
        return _mix([(rest, skills), *parts]), caution

    def _notes(self, best: TaskDefinition, by_task: Mapping[TaskDefinition, float]) -> tuple[str, ...]:
        """Avvisi su ciò che un modello di testo non sa fare da solo."""
        if best.note:
            return (best.note,)
        # Cercare sul web serve spesso anche quando non è il lavoro più probabile
        may_need_web = any(
            task.note == "needs_web" and chance > self._web_chance for task, chance in by_task.items()
        )
        return ("needs_web",) if may_need_web else ()

    def _level(self, difficulty: float) -> str:
        if difficulty >= self._levels["hard"]:
            return "hard"
        return "medium" if difficulty >= self._levels["medium"] else "simple"

    @staticmethod
    def _estimate_answer(
        prompt: str, task: TaskDefinition, variant: TaskVariant, input_tokens: int, usual_answer: float
    ) -> int:
        requested = requested_length(prompt)
        if requested is not None:
            return round_estimate(_clamp(requested, MIN_ANSWER_TOKENS, MAX_ANSWER_TOKENS))
        tokens = max(usual_answer, input_tokens * variant.answer_per_input)
        return round_estimate(_clamp(tokens, MIN_ANSWER_TOKENS, task.answer_max))
