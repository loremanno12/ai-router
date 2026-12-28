"""Tipi di risultato descritti in `deliverables.json`: valori immutabili, senza logica di lettura."""
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, NamedTuple, Optional

from ..core.paths import RESOURCES
from ..core.storage import read_json

DELIVERABLES_FILE = RESOURCES / "deliverables.json"

@dataclass(frozen=True, eq=False)
class Kind:
    """Un tipo di risultato: come riconoscerlo, quanto lavoro richiede, come va fatto."""

    id: str
    label: Mapping[str, str]
    task: str
    variant: str
    difficulty: float
    answer_tokens: float
    skills: Optional[Mapping[str, float]]
    needs_web: bool
    stands_alone: bool  # basta il nome, senza "crea" davanti
    board: Optional[str]  # la classifica di Arena, se lo crea un modello di immagini o video
    leads_to: tuple[str, ...]  # "il codice di un sito" è un sito
    unless: Optional[re.Pattern]
    pattern: Optional[re.Pattern]
    data: Mapping[str, Any]  # ruolo, parti, regole e campi: li usa `improver.py`

    def fits(self, request: str) -> bool:
        return not (self.unless and self.unless.search(request))

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> "Kind":
        task, variant = data["variant"].split("/")
        return cls(
            id=data["id"],
            label=data["label"],
            task=task,
            variant=variant,
            difficulty=data["difficulty"],
            answer_tokens=data["answer_tokens"],
            skills=data.get("skills"),
            needs_web=data.get("needs_web", False),
            stands_alone=data.get("stands_alone", False),
            board=data.get("board"),
            leads_to=tuple(data.get("leads_to", ())),
            unless=re.compile(f"(?i){data['unless']}") if "unless" in data else None,
            pattern=re.compile(f"(?i){data['pattern']}") if "pattern" in data else None,
            data=data,
        )


@dataclass(frozen=True)
class Wanted:
    """Il risultato chiesto. `details` è ciò che segue il nome: "sull'energia solare in Italia"."""

    kind: Kind
    details: str
    inside: Optional["Wanted"] = None  # per un prompt, ciò che quel prompt dovrà creare


class Reading(NamedTuple):
    wanted: Optional[Wanted]
    request: str  # uguale a quella ricevuta, salvo un nome scritto male: "reporti" -> "report"


def load_deliverables(path: Path = DELIVERABLES_FILE) -> dict[str, Any]:
    return read_json(path)
