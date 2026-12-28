"""Campi personalizzabili e rilevamento del materiale necessario al compito."""
import re
from dataclasses import dataclass, replace
from typing import Any, Collection, Mapping, Optional

from .deliverables import Wanted
from .request import TaskAnalysis
from .text import looks_like_code

LANGUAGES = ("it", "en")
Text = Mapping[str, str]  # lo stesso testo nelle due lingue

# "questo testo", "the following email", "il testo qui sotto"
POINTING = r"(?:quest[oaie]|quest'|seguent[ei]|allegat[oaie]|this|these|the following|attached)"
OWNED = r"(?:mi[oae]|miei|nostr[oaie]|my|our)"
ARTICLE = r"(?:il|lo|la|l'|i|gli|le|del|dello|della|dell'|dei|degli|delle|the)"
ADJECTIVES = r"(?:(?!(?:il|lo|la|i|gli|le|di|del|della|in|per|con|the|an?|of|for|to|with)\b)[\w-]+\s+){0,2}?"
BELOW = r"(?:seguent[ei]|allegat[oaie]|qui sotto|che segue|below|attached)"
AVAILABLE = r"(?:ho|abbiamo|ecco|i have|we have|here (?:is|are))\b.{0,25}?"

QUESTION = re.compile(
    r"(?i)^\W*(qual[ei]?|cosa|come|perché|che|chi|quando|quanto|dove|è|sono|what|which|how|why|who|when"
    r"|where|is|are|does|can)\b[^\n]*\?\s*$"
)
QUOTED = re.compile(r"[\"“«][^\"”»\n]{8,}[\"”»]|(?<!\w)'[^'\n]{8,}'(?!\w)")
MATERIAL_CHARS = 12
LONG_MATERIAL_CHARS = 500

@dataclass(frozen=True)
class Field:
    """Un dettaglio che si può scrivere nella pagina, senza toccare il prompt."""

    id: str
    label: Text
    hint: Text
    ask: Optional[Text] = None  # come l'IA lo chiede, se resta vuoto
    known: Optional[re.Pattern] = None  # come si riconosce se è già nella richiesta
    look_after_name: bool = False  # cercarlo solo dopo il nome del risultato
    is_long: bool = False
    is_essential: bool = False  # senza, la risposta sarebbe povera
    value: str = ""

    @classmethod
    def read(cls, name: str, data: Mapping[str, Any]) -> "Field":
        return cls(
            id=name,
            label=data["label"],
            hint=data["hint"],
            ask=data["ask"],
            known=re.compile(data["known"]),
            look_after_name=data.get("look_after_name", False),
            is_long=data.get("is_long", False),
        )

    @classmethod
    def from_line(cls, name: str, line: Text, is_long: bool = False) -> "Field":
        """Da una riga da completare: "Testo: [incolla qui il testo]"."""
        label, hint = {}, {}
        for language in LANGUAGES:
            label[language], _, rest = line[language].partition(": ")
            hint[language] = rest.strip("[]")
        return cls(name, label, hint, is_long=is_long, is_essential=True)

    def is_known(self, request: str, details: str) -> bool:
        return bool(self.known and self.known.search(details if self.look_after_name else request))

    def line(self, language: str) -> str:
        value = self.value or f"[{self.hint[language]}]"
        separator = "\n" if "\n" in value or (self.is_long and self.value) else " "
        return f"{self.label[language]}:{separator}{value}"

    def to_dict(self, language: str) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label[language],
            "hint": self.hint[language],
            "value": self.value,
            "long": self.is_long,
            "essential": self.is_essential,
        }

@dataclass(frozen=True)
class _Material:
    field: Field
    tasks: Collection[str]
    not_tasks: Collection[str]
    is_code: bool
    pointed: re.Pattern
    available: re.Pattern
    owned: re.Pattern
    with_article: re.Pattern
    also: Optional[re.Pattern]


@dataclass(frozen=True)
class _FoundMaterial:
    field: Field
    is_attached: bool

def _optional(pattern: Optional[str]) -> Optional[re.Pattern]:
    return re.compile(pattern) if pattern else None

class PromptFields:
    """Riconosce le informazioni mancanti, senza riscrivere il prompt."""

    def __init__(self, data: Mapping[str, Any], deliverables: Mapping[str, Any]) -> None:
        self._works_on_material = frozenset(data["works_on_material"])
        self._cites_with_article = frozenset(data["cites_with_article"])
        self._materials = [self._read_material(material) for material in data["materials"]]
        self._error_message = data["error_message"]
        self._error_field = Field.from_line("error", data["error_message"], is_long=True)
        self._target_language = data["target_language"]
        self._language_field = Field.from_line("language", data["target_language"])
        self._unclear_fields = [
            Field.from_line(f"unclear_{number}", line) for number, line in enumerate(data["unclear"])
        ]
        self._fields = {name: Field.read(name, item) for name, item in deliverables["fields"].items()}
        self._fields_of_tasks = deliverables["fields_of_tasks"]
        blanks = [*self._unclear_fields, self._error_field, self._language_field]
        blanks.extend(material.field for material in self._materials)
        self.placeholder_lines = frozenset(item.line(lang) for item in blanks for lang in LANGUAGES)

    @staticmethod
    def _read_material(material: Mapping[str, Any]) -> _Material:
        noun = rf"{ADJECTIVES}(?:{material['nouns']})\b"
        return _Material(
            field=Field.from_line("material", material, is_long=True),
            tasks=material.get("tasks", ()),
            not_tasks=material.get("not_tasks", ()),
            is_code=material.get("is_code", False),
            pointed=re.compile(
                rf"(?i)\b{POINTING}\s*{noun}|\b(?:{material['nouns']})\s+(?:[\w']+\s+)?{BELOW}\b"
            ),
            available=re.compile(rf"(?i)\b{AVAILABLE}\b{noun}"),
            owned=re.compile(rf"(?i)\b{OWNED}\s+{noun}"),
            with_article=re.compile(
                rf"(?i)\b{ARTICLE}\s*(?:[\w-]+\s+)?(?:{material['nouns']})\b(?!\s+\d)"
            ),
            also=_optional(material.get("also")),
        )

    def collect(
        self,
        prompt: str,
        analysis: TaskAnalysis,
        wanted: Optional[Wanted],
        material: Optional[_FoundMaterial],
        details: Mapping[str, str],
    ) -> tuple[Field, ...]:
        """I dettagli che mancano, prima quelli essenziali, con ciò che è già stato scritto."""
        if analysis.uncertain and analysis.vague:
            missing = list(self._unclear_fields)
        else:
            missing = self._blank_fields(prompt, analysis, material)
            missing += self._optional_fields(prompt, analysis, wanted)
        found = []
        for item in missing:
            raw = details.get(item.id, "")
            value = raw.strip("\r\n") if item.is_long and raw.strip() else raw.strip()
            found.append(replace(item, value=value))
        return tuple(sorted(found, key=lambda item: not item.is_essential))

    def _optional_fields(
        self, prompt: str, analysis: TaskAnalysis, wanted: Optional[Wanted]
    ) -> list[Field]:
        if wanted:
            about = wanted.inside or wanted
            names, request_details = about.kind.data.get("fields", ()), about.details
        else:
            variant = f"{analysis.task}/{analysis.variant}"
            names = () if analysis.uncertain else self._fields_of_tasks.get(variant, ())
            request_details = prompt
        is_for_prompt = wanted is not None and wanted.inside is not None
        fields = []
        for name in names:
            item = self._fields[name.rstrip("!")]
            if not item.is_known(prompt, request_details):
                # In un prompt da riutilizzare i dettagli possono restare campi da compilare
                fields.append(replace(item, is_essential=name.endswith("!") and not is_for_prompt))
        return fields

    def _blank_fields(
        self, prompt: str, analysis: TaskAnalysis, material: Optional[_FoundMaterial]
    ) -> list[Field]:
        """Ciò che va incollato o indicato per forza: finché manca, la riga resta da completare."""
        variant = f"{analysis.task}/{analysis.variant}"
        fields = []
        if material and not material.is_attached:
            fields.append(material.field)
            error = self._error_message
            is_wanted = variant == error["variant"] and re.search(error["if"], prompt)
            if is_wanted and not re.search(error["unless"], prompt):
                fields.append(self._error_field)
        target = self._target_language
        if variant in target["variants"] and not re.search(target["unless"], prompt):
            fields.append(self._language_field)
        return fields


    def find_material(self, prompt: str, analysis: TaskAnalysis) -> Optional[_FoundMaterial]:
        """Il testo, il codice o i dati di cui parla la richiesta, se ne cita."""
        task = analysis.task
        materials = [
            material
            for material in self._materials
            if task not in material.not_tasks
            and (
                not material.tasks
                or task in material.tasks
                or (analysis.uncertain and not material.is_code)  # il lavoro è solo un'ipotesi
            )
        ]

        # Prima "questo testo", che è esplicito
        for material in materials:
            for pattern in filter(None, (material.pointed, material.also)):
                match = pattern.search(prompt)
                if match:
                    is_attached = self._is_attached(prompt, match.end(), material.is_code)
                    return _FoundMaterial(material.field, is_attached)

        # Poi "ho un testo"; "il mio testo" e "la riunione" solo nei lavori che partono da lì
        starts_from_it = f"{task}/{analysis.variant}" in self._works_on_material
        if not starts_from_it and not analysis.uncertain:
            return None
        for material in materials:
            patterns = [material.available]
            if starts_from_it:
                patterns.append(material.owned)
            if starts_from_it and task in self._cites_with_article:
                patterns.append(material.with_article)
            for pattern in patterns:
                match = pattern.search(prompt)
                if match:
                    is_content = re.search(r"[:\n]", prompt[: match.start()])
                    is_attached = bool(is_content) or self._is_attached(
                        prompt, match.end(), material.is_code
                    )
                    return _FoundMaterial(material.field, is_attached)
        return None

    @staticmethod
    def _is_attached(prompt: str, position: int, is_code: bool) -> bool:
        """Dopo "questo testo" c'è davvero il testo?"""
        if "```" in prompt or len(prompt) > LONG_MATERIAL_CHARS:
            return True
        rest = prompt[position:]
        _, separator, after = re.sub(r"\n", ":", rest, count=1).partition(":")
        if is_code:
            return any(looks_like_code(line) for line in (*rest.split("\n"), after.strip()))
        if QUOTED.search(rest):
            return True
        return bool(separator) and len(after.strip()) >= MATERIAL_CHARS and not QUESTION.match(after)
