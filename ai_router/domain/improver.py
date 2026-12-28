"""Miglioramento conservativo: anteprima, campi e testo copiabile."""
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping, Optional

from ..core.paths import RESOURCES
from ..core.storage import read_json
from .deliverables import Wanted
from .grammar import PROMPT
from .prompt_fields import LANGUAGES, LONG_MATERIAL_CHARS, Field, PromptFields
from .prompt_sections import PromptSections
from .request import TaskAnalysis
from .text import COMMON_WORDS, PROTECTED

IMPROVEMENTS_FILE = RESOURCES / "improvements.json"

SEPARATOR = "---"

OWN_SECTION = re.compile(
    r"(?im)^[^\w\n]{0,9}(requisiti|vincoli|specifiche|regole|struttura|requirements|constraints|specifications|rules"
    r"|structure)[^\w\n]{0,3}:"
)
LIST_MARK = re.compile(r"^\s*(?:\d+\.|-)\s+")

@dataclass(frozen=True)
class Improvement:
    prompt: str
    added: str = ""  # la parte finale di `prompt`, scritta da AI Router
    is_incomplete: bool = False  # restano righe da completare, come "Testo: [incolla qui...]"
    fields: tuple[Field, ...] = ()

def load_improvements(path: Path = IMPROVEMENTS_FILE) -> dict[str, Any]:
    return read_json(path)

class Improver:
    def __init__(self, data: Mapping[str, Any], deliverables: Mapping[str, Any]) -> None:
        self._fields = PromptFields(data, deliverables)
        self._sections = PromptSections(data, deliverables)
        self._known = self._fields.placeholder_lines.union(self._sections.known_lines(deliverables["kinds"]))
        self._enough = [re.compile(pattern) for pattern in data["enough"]]
        texts = deliverables["texts"]
        self._known_sentences = [
            re.compile(re.escape(template[language]).replace(r"\{items\}", ".+"))
            for template in (texts["ask"], texts["assume"], texts["prompt"]["blanks"])
            for language in LANGUAGES
        ]

    def _is_known(self, line: str) -> bool:
        plain = LIST_MARK.sub("", line).strip()
        return plain in self._known or any(pattern.fullmatch(plain) for pattern in self._known_sentences)

    def own_request(self, prompt: str) -> str:
        """Il prompt senza le righe aggiunte da AI Router: l'analisi guarda solo la richiesta."""
        lines = prompt.split("\n")
        kept = [line for line in lines if not self._is_known(line)]
        if len(kept) == len(lines):
            return prompt
        own = re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()
        return own.removesuffix(SEPARATOR).strip() or prompt

    def improve(
        self,
        prompt: str,
        analysis: TaskAnalysis,
        language: str,
        wanted: Optional[Wanted] = None,
        details: Optional[Mapping[str, str]] = None,
    ) -> Improvement:
        """`details` sono i campi compilati nella pagina: nome del campo -> testo."""
        if OWN_SECTION.search(prompt) or any(map(self._is_known, prompt.split("\n"))):
            return self._result(prompt)  # è già completo, o lo sta completando
        own = self._capitalize(prompt, language)
        if any(pattern.search(prompt) for pattern in self._enough):
            return Improvement(own)

        material = self._fields.find_material(prompt, analysis)
        fields = self._fields.collect(prompt, analysis, wanted, material, details or {})
        written = [item.line(language) for item in fields if item.value or not item.ask]
        sections = ["\n".join(written)] if written else []
        context = "\n".join([prompt, *written])
        closing = self._sections.closing(fields, wanted, analysis, language)
        if any(item.ask and not item.value and item.is_essential for item in fields):
            sections += closing
            closing = []
        if wanted and wanted.kind.id == PROMPT:
            sections += self._sections.for_prompt(wanted, fields, language, context)
        elif wanted and wanted.kind.data.get("rules"):
            sections += self._sections.for_result(wanted.kind, context, language)
        elif not (analysis.uncertain and analysis.vague):
            sections += self._sections.requirements(context, analysis, material is not None, language)
        sections += closing

        if not sections:
            return replace(self._result(own), fields=fields)
        if len(prompt) > LONG_MATERIAL_CHARS:
            sections.insert(0, SEPARATOR)  # così non sembrano parte del testo incollato
        added = "\n\n".join(sections)
        return replace(self._result(f"{own}\n\n{added}", added), fields=fields)


    def _result(self, prompt: str, added: str = "") -> Improvement:
        incomplete = any(line.strip() in self._fields.placeholder_lines for line in prompt.split("\n"))
        return Improvement(prompt, added, incomplete)

    @staticmethod
    def _capitalize(prompt: str, language: str) -> str:
        first = re.match(r"[a-zàèéìòù]+'?", prompt)
        if not first or PROTECTED.match(prompt):
            return prompt
        # Solo parole conosciute: "npm install" e "iPhone" devono restare così
        if first[0] in COMMON_WORDS[language]:
            return prompt[0].upper() + prompt[1:]
        return prompt
