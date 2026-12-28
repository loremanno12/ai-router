"""Profilo di una richiesta e definizioni dei compiti: valori senza stato mutabile del servizio."""
from dataclasses import dataclass
from typing import Mapping, Optional

from .deliverables import Wanted


@dataclass(frozen=True)
class TaskAnalysis:
    task: str
    variant: str
    label: Mapping[str, str]
    skills: Mapping[str, float]  # quanto conta ogni competenza, in tutto 1
    confidence: float
    uncertain: bool  # il tipo di lavoro è solo un'ipotesi
    vague: bool  # non si capisce proprio che cosa serve
    difficulty: float
    level: str
    input_tokens: int
    answer_tokens: int
    caution: float = 0.0  # abilità in più da chiedere dove un errore costa caro
    notes: tuple[str, ...] = ()
    wanted: Optional[Wanted] = None  # il risultato da creare, se la richiesta lo nomina


@dataclass(frozen=True, eq=False)
class TaskVariant:
    id: str
    label: Mapping[str, str]
    skills: Mapping[str, float]
    answer_per_input: float  # le traduzioni sono lunghe quanto il testo


@dataclass(frozen=True, eq=False)  # ognuno è diverso dagli altri: può fare da chiave
class TaskDefinition:
    id: str
    field: Optional[str]  # la competenza dell'argomento: per la salute, "medicine"
    caution: float
    note: Optional[str]
    answer_max: float
    variants: tuple[TaskVariant, ...]
