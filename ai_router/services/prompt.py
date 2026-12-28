"""Dal testo ai campi, al prompt copiabile e al profilo del compito. Nessuna rete."""
from dataclasses import dataclass, replace
from typing import Any, Mapping, Optional, Sequence

from ..domain.analysis import TaskAnalyzer
from ..domain.deliverables import DeliverableReader, Wanted, load_deliverables
from ..domain.features import Learned
from ..domain.grammar import PROMPT
from ..domain.improver import Improvement, Improver, load_improvements
from ..domain.prompt_fields import Field
from ..domain.request import TaskAnalysis
from ..domain.text import detect_language, tidy
from .ports import LocalReader


@dataclass(frozen=True)
class PreparedPrompt:
    language: str
    wanted: Optional[Wanted]
    analysis: TaskAnalysis
    improvement: Improvement


class PromptService:
    def __init__(self, tasks: Mapping[str, Any], model: LocalReader, threshold: float) -> None:
        deliverables = load_deliverables()
        self._reader = DeliverableReader(deliverables, is_word=lambda word: model.count_tokens(word) == 1)
        self._analyzer = TaskAnalyzer(tasks, model, Learned.load(), threshold)
        self._improver = Improver(load_improvements(), deliverables)

    def prepare(self, prompt: str, ui_language: str, details: Optional[Mapping[str, str]]) -> PreparedPrompt:
        language = detect_language(prompt, ui_language)
        text = tidy(prompt, language)
        wanted, text = self._read_wanted(text, language)
        analysis = self._analyzer.analyze(self._improver.own_request(text), wanted)
        if analysis.task == "image" and wanted is None and not analysis.uncertain:
            wanted = Wanted(self._reader.kinds["image"], text)
        improvement = self._improver.improve(text, analysis, language, wanted, details)
        analysis = self._analyze_details(text, wanted, improvement.fields) or analysis
        analysis = replace(analysis, input_tokens=self._analyzer.count_tokens(improvement.prompt))
        return PreparedPrompt(language, wanted, analysis, improvement)

    def _read_wanted(self, text: str, language: str) -> tuple[Optional[Wanted], str]:
        """Il risultato chiesto, e il testo con il suo nome corretto se era scritto male."""
        own = self._improver.own_request(text)
        wanted, corrected = self._reader.read(own, language)
        return wanted, text.replace(own, corrected, 1)

    def _analyze_details(
        self, text: str, wanted: Optional[Wanted], fields: Sequence[Field]
    ) -> Optional[TaskAnalysis]:
        """L'analisi che tiene conto anche dei dettagli scritti nei campi, se ce ne sono."""
        filled = {item.id: item.value for item in fields if item.value}
        if not filled:
            return None
        written = "\n".join(filled.values())
        if wanted:
            about = wanted.inside or wanted
            enriched = replace(about, details=f"{about.details} {written}")
            wanted = replace(wanted, inside=enriched) if wanted.inside else enriched
        # La lunghezza del risultato interno non è la lunghezza del prompt per ottenerlo.
        if filled.get("length") and not (wanted and wanted.kind.id == PROMPT):
            written = "\n".join(
                f"in {value}" if name == "length" else value for name, value in filled.items()
            )
        return self._analyzer.analyze(f"{self._improver.own_request(text)}\n{written}", wanted)
