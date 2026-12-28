"""Regole di composizione del prompt, indipendenti dai controlli della pagina."""
import re
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, Optional, Sequence

from .deliverables import Kind, Wanted
from .features import EXPERT_ROLE, OFFLINE, OUTLINE_ONLY
from .prompt_fields import LANGUAGES, Field, Text, _optional
from .request import TaskAnalysis
from .text import looks_like_code

SHORT_REQUEST_WORDS = 4
RICH_REQUEST_WORDS = 60  # chi scrive tanto ha già deciso la struttura
LONG_REQUEST_WORDS = 120
MOST_RULES_WHEN_RICH = 3
MOST_QUESTIONS = 4
WORTH_DECLARING = 0.3  # sotto questa difficoltà le scelte lasciate all'IA non si dichiarano

@dataclass(frozen=True)
class _Line:
    text: Text
    topic: Optional[re.Pattern]
    only_if: Optional[re.Pattern]
    unless: Optional[re.Pattern]
    needs_material: bool
    needs_no_code: bool

    def fits(self, prompt: str, has_material: bool, has_code: bool) -> bool:
        if self.needs_material and not has_material or self.needs_no_code and has_code:
            return False
        if self.only_if and not self.only_if.search(prompt):
            return False
        return not (self.unless and self.unless.search(prompt))

    def is_covered(self, prompt: str) -> bool:
        return bool(self.topic and self.topic.search(prompt))

def _numbered(rows: Sequence[str]) -> list[str]:
    return [f"{number}. {row}" for number, row in enumerate(rows, 1)]

class PromptSections:
    """Costruisce le sezioni di un testo o di un meta-prompt dai modelli editoriali."""

    def __init__(self, data: Mapping[str, Any], deliverables: Mapping[str, Any]) -> None:
        self._count = data["count"]
        self._title = data["title"]
        topics = {name: re.compile(pattern) for name, pattern in data["topics"].items()}
        self._lines = {
            variant: [
                _Line(
                    text=line,
                    topic=topics[line["topic"]] if "topic" in line else None,
                    only_if=_optional(line.get("if")),
                    unless=_optional(line.get("unless")),
                    needs_material=line.get("with_material", False),
                    needs_no_code=line.get("without_code", False),
                )
                for line in lines
            ]
            for variant, lines in data["lines"].items()
        }
        self._texts = deliverables["texts"]

    def requirements(self, prompt: str, analysis: TaskAnalysis, has_material: bool, language: str) -> list[str]:
        rules = self._requirements(prompt, analysis, has_material)
        return self._list(self._title, [rule[language] for rule in rules], language)

    def known_lines(self, kinds: Sequence[Mapping[str, Any]]) -> Iterator[str]:
        """Ciò che AI Router può aver aggiunto a un prompt, riga per riga e senza numeri d'elenco."""
        prompt = self._texts["prompt"]
        for language in LANGUAGES:
            yield self._texts["no_web"][language]
            yield self._texts["outline"][language]
            yield from (line.text[language] for lines in self._lines.values() for line in lines)
            yield from (f"{title[language]}:" for title in (self._title, self._texts["parts"], self._texts["rules"]))
            yield f"{prompt['style'][language]}:"
            for name in ("intro", "goal", "given", "rules", "format", "image_intro", "video_intro"):
                yield prompt[name][language]
            for name in ("generic", "image", "video", "text_style", "media_style"):
                yield from prompt[name][language]
            for kind in kinds:
                yield from kind.get("parts", {}).get(language, ())
                yield from kind.get("rules", {}).get(language, ())
                if "parts" in kind:
                    yield self._part_names(kind, language)
                if "role" in kind:
                    yield self._texts["role"][language].format(role=kind["role"][language])
                    yield prompt["role"][language].format(role=kind["role"][language])

    @staticmethod
    def _list(title: Text, rows: Sequence[str], language: str) -> list[str]:
        return ["\n".join([f"{title[language]}:", *(f"- {row}" for row in rows)])] if rows else []

    def for_result(self, kind: Kind, prompt: str, language: str) -> list[str]:
        """Come va fatto il risultato: chi deve essere l'IA, le parti, le regole."""
        data = kind.data
        parts = data.get("parts", {}).get(language, [])
        if parts and OUTLINE_ONLY.search(prompt):
            return [self._texts["outline"][language]]
        rules = self._rules(kind, prompt, language)
        is_rich = len(prompt.split()) >= RICH_REQUEST_WORDS
        sections = []
        if "role" in data and not is_rich and not EXPERT_ROLE.search(prompt):
            sections.append(self._texts["role"][language].format(role=data["role"][language]))
        if parts and not is_rich:
            sections.append("\n".join([f"{self._texts['parts'][language]}:", *_numbered(parts)]))
        return sections + self._list(
            self._texts["rules"], rules[:MOST_RULES_WHEN_RICH] if is_rich else rules, language
        )

    def _rules(self, kind: Kind, prompt: str, language: str) -> list[str]:
        if kind.needs_web and OFFLINE.search(prompt):
            return [self._texts["no_web"][language]]
        if "rules" in kind.data:
            return kind.data["rules"][language]
        # Anche i risultati senza scaletta fissa (codice, versi, riassunti) hanno
        # requisiti specifici; non riproporre quelli già presenti nella richiesta.
        lines = self._lines.get(f"{kind.task}/{kind.variant}", ())
        return [
            line.text[language] for line in lines
            if line.fits(prompt, False, False) and not line.is_covered(prompt)
        ][:MOST_RULES_WHEN_RICH]

    def for_prompt(
        self, wanted: Wanted, fields: Sequence[Field], language: str, prompt: str
    ) -> list[str]:
        """Che cosa deve contenere il prompt richiesto, secondo ciò che dovrà creare."""
        texts = self._texts["prompt"]
        inside = wanted.inside.kind if wanted.inside else None
        style = list(texts["text_style"][language])
        if inside and inside.board:
            medium = "video" if inside.board.startswith("video") else "image"
            intro, rows = texts[f"{medium}_intro"][language], _numbered(texts[medium][language])
            style = inside.data["rules"][language][:2] + texts["media_style"][language]
        elif inside:
            intro, rows = texts["intro"][language], self._prompt_rows(inside, fields, language, prompt)
        else:
            intro, rows = texts["intro"][language], _numbered(texts["generic"][language])
        return ["\n".join([intro, *rows]), *self._list(texts["style"], style, language)]

    def _prompt_rows(
        self, inside: Kind, fields: Sequence[Field], language: str, prompt: str
    ) -> list[str]:
        texts, data = self._texts["prompt"], inside.data
        blanks = [f"[{item.label[language].lower()}]" for item in fields if item.ask and not item.value]
        if "role" in data:
            rows = [texts["role"][language].format(role=data["role"][language])]
        else:
            rows = [texts["generic"][language][0]]
        rows.append(texts["goal"][language])
        if blanks:
            rows.append(texts["blanks"][language].format(items=", ".join(blanks)))
        else:
            rows.append(texts["given"][language])
        if "parts" in data:
            rows.append(self._part_names(data, language))
        useful = self._rules(inside, prompt, language)
        if useful:
            rules = [f"   - {rule}" for rule in useful]
            rows.append("\n".join([texts["rules"][language], *rules]))
        rows.append(texts["format"][language])
        return _numbered(rows)

    def _part_names(self, kind: Mapping[str, Any], language: str) -> str:
        """Le parti in una riga: "sintesi, contesto, metodo, risultati"."""
        names = [part.split(":")[0] for part in kind["parts"][language]]
        items = ", ".join(name[0].lower() + name[1:] if not name.isupper() else name for name in names)
        return self._texts["prompt"]["parts"][language].format(items=items)

    def closing(
        self, fields: Sequence[Field], wanted: Optional[Wanted], analysis: TaskAnalysis, language: str
    ) -> list[str]:
        """Che cosa l'IA deve chiedere prima di iniziare, oppure scegliere da sola.

        Per un risultato con un nome si chiede tutto in una volta; per una domanda solo ciò
        senza cui la risposta sarebbe povera. Per immagini, video e prompt i dettagli restano
        nei campi: lì l'IA non può fare domande.
        """
        if wanted and (wanted.kind.board or wanted.inside):
            return []
        missing = [item for item in fields if item.ask and not item.value]
        essential = [item for item in missing if item.is_essential]
        difficulty = wanted.kind.difficulty if wanted else analysis.difficulty
        if essential:
            template = self._texts["ask"]
            missing = essential
        elif missing and not wanted and difficulty > WORTH_DECLARING:
            template = self._texts["assume"]
        else:
            return []
        *first, last = [item.ask[language] for item in missing[:MOST_QUESTIONS]]
        items = f"{', '.join(first)}{self._texts['and'][language]}{last}" if first else last
        return [template[language].format(items=items)]

    def _requirements(self, prompt: str, analysis: TaskAnalysis, has_material: bool) -> list[Text]:
        """Pochi requisiti adatti al tipo di lavoro, se la richiesta non li contiene già."""
        name = "general" if analysis.uncertain else f"{analysis.task}/{analysis.variant}"
        has_code = "```" in prompt or any(map(looks_like_code, prompt.split("\n")))
        fitting = [
            line for line in self._lines.get(name, ()) if line.fits(prompt, has_material, has_code)
        ]
        missing = [line for line in fitting if not line.is_covered(prompt)]
        if not missing:
            return []

        # Quanto aggiungere: di più se il lavoro è difficile, di meno se la richiesta è breve
        # o già ricca di indicazioni
        count = self._count[analysis.level] - (len(fitting) - len(missing)) // 2
        words = len(prompt.split())
        if analysis.level == "simple" and words <= SHORT_REQUEST_WORDS:
            count -= 1
        if words >= LONG_REQUEST_WORDS:
            count = min(count, self._count["simple"])
        return [line.text for line in missing[:max(1, count)]]
