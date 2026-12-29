"""Dal testo ai campi, al prompt copiabile e al profilo del compito. Nessuna rete."""
import logging
import re
from dataclasses import dataclass, replace
from typing import Any, Collection, Iterator, Mapping, Optional, Sequence, Union

from ..core.on_demand import OnDemand
from ..domain.analysis import TaskAnalyzer
from ..domain.capitals import CapitalCorrector, load_capitals
from ..domain.certainty import Suggestion
from ..domain.deliverables import DeliverableReader, Wanted, load_deliverables
from ..domain.features import Learned, requested_length
from ..domain.grammar import LEAD, PROMPT, QUESTION_START, TRANSFORM
from ..domain.improver import Improvement, Improver, load_improvements
from ..domain.lexicon import Lexicon, plain
from ..domain.prompt_fields import Field
from ..domain.request import TaskAnalysis
from ..domain.spelling import Checked, Correction, SpellingCorrector
from ..domain.text import detect_language, tidy
from .ports import LocalJudge, LocalReader

logger = logging.getLogger(__name__)

Corrector = Union[SpellingCorrector, CapitalCorrector]


@dataclass(frozen=True)
class PreparedPrompt:
    language: str
    wanted: Optional[Wanted]
    analysis: TaskAnalysis
    improvement: Improvement
    corrections: tuple[Correction, ...] = ()
    suggestions: tuple[Suggestion, ...] = ()


class PromptService:
    def __init__(
        self, tasks: Mapping[str, Any], model: LocalReader, threshold: float,
        judge: Optional[LocalJudge] = None, idle_seconds: float = 300.0,
    ) -> None:
        deliverables = load_deliverables()
        names = {word for kind in deliverables["kinds"] for name in kind["words"] for word in re.findall(r"[^\W\d_]+", name.lower())}
        self._lexicon = OnDemand(Lexicon, "Vocabolario", idle_seconds)
        judges = [judge, None] if judge else [None]  # se il modello non funziona resta il solo vocabolario
        self._capitals = [CapitalCorrector(load_capitals(), self._lexicon.load, item) for item in judges]
        names |= self._capitals[0].newer
        self._spellers = [SpellingCorrector(self._lexicon.load, item, names) for item in judges]
        self._reader = DeliverableReader(deliverables, is_word=lambda word: model.count_tokens(word) == 1)
        self._analyzer = TaskAnalyzer(tasks, model, Learned.load(), threshold)
        self._improver = Improver(load_improvements(), deliverables)

    def prepare(
        self, prompt: str, ui_language: str, details: Optional[Mapping[str, str]], keep: Collection[str] = (),
        is_finished: bool = False, accept: Optional[Mapping[str, str]] = None,
    ) -> PreparedPrompt:
        """`keep` sono le parole da lasciare com'erano: l'utente ne ha annullato la correzione. `accept`
        quelle proposte che ha scelto: com'era scritta -> come va scritta.

        Un prompt già finito, scritto dal modello remoto, si analizza ma non si completa né si corregge.
        """
        language = detect_language(prompt, ui_language)
        text, corrections, suggestions = self._correct(
            self._spellers, tidy(prompt, language), language, keep, accept
        )
        checked = text
        wanted, text = self._read_wanted(text, language, keep)
        corrections += tuple(_name_corrections(checked, text))
        # «reporti» può averlo già corretto chi legge la richiesta
        suggestions = tuple(item for item in suggestions if item.word in text)
        likely = _as_probably_meant(text, suggestions)
        analysis = self._analyzer.analyze(self._improver.own_request(likely), wanted)
        if analysis.task == "image" and wanted is None and not analysis.uncertain and not _is_question(text):
            wanted = Wanted(self._reader.kinds["image"], text)
        # L'analisi legge il testo senza le nuove maiuscole, come quelli su cui è stata addestrata
        written, capitals, _ = self._correct(self._capitals, text, language, keep)
        corrections = _joined(corrections + capitals)
        if is_finished:
            improvement, corrections, suggestions = Improvement(prompt.strip()), (), ()
        else:
            improvement = self._improver.improve(written, analysis, language, wanted, details)
        analysis = self._analyze_details(likely, wanted, improvement.fields, details or {}) or analysis
        analysis = replace(analysis, input_tokens=self._analyzer.count_tokens(improvement.prompt))
        suggestions = tuple(
            replace(item, options=tuple(self._capitals[0].spelled(option, language) for option in item.options))
            for item in suggestions
        )
        return PreparedPrompt(language, wanted, analysis, improvement, corrections, suggestions)

    def warm(self) -> None:
        self._lexicon.load()

    def wanted(self, text: str, language: str) -> Optional[Wanted]:
        """Il risultato che la richiesta chiede di creare, se lo nomina."""
        return self._reader.read(text, language).wanted

    @staticmethod
    def _correct(
        correctors: Sequence[Corrector], text: str, language: str, keep: Collection[str], *choices: Any
    ) -> Checked:
        for corrector in correctors:
            try:
                return Checked(*corrector.correct(text, language, keep, *choices))
            except Exception:  # è un aiuto in più: se non funziona, il consiglio arriva lo stesso
                logger.exception("La correzione del testo non funziona")
        return Checked(text)

    def _read_wanted(self, text: str, language: str, keep: Collection[str]) -> tuple[Optional[Wanted], str]:
        """Il risultato chiesto, e il testo con il suo nome corretto se era scritto male."""
        own = self._improver.own_request(text)
        wanted, corrected = self._reader.read(own, language)
        if set(map(plain, keep)) & {plain(item.before) for item in _name_corrections(own, corrected)}:
            return wanted, text
        return wanted, text.replace(own, corrected, 1)

    def _analyze_details(
        self, text: str, wanted: Optional[Wanted], fields: Sequence[Field], details: Mapping[str, str]
    ) -> Optional[TaskAnalysis]:
        """L'analisi che tiene conto anche dei dettagli scritti nei campi, se ce ne sono."""
        filled = {item.id: item.value for item in fields if item.value}
        # I campi del modello remoto hanno altri nomi: per le stime conta quello che dice la lunghezza
        lengths = (value for value in details.values() if len(value.split()) <= 6 and requested_length(f"in {value}") is not None)
        filled.setdefault("length", next(lengths, ""))
        filled = {name: value for name, value in filled.items() if value}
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


def _as_probably_meant(text: str, suggestions: Sequence[Suggestion]) -> str:
    """Il testo con l'alternativa migliore di ogni parola dubbia: lo legge solo l'analisi.

    Il prompt resta com'è scritto, ma «un mtuo a tasso fisso» è comunque una domanda di finanza.
    """
    for item in suggestions:
        text = re.sub(rf"(?<!\w){re.escape(item.word)}(?!\w)", item.options[0], text)
    return text


def _is_question(text: str) -> bool:
    """«Quanto costa un logo» o «descrivi questa foto» vogliono una risposta, non un'immagine."""
    start = LEAD.match(text).end()
    return "?" in text or bool(QUESTION_START.match(text, start) or TRANSFORM.match(text, start))


def _joined(corrections: Sequence[Correction]) -> tuple[Correction, ...]:
    """«milno» → «milano» e poi «milano» → «Milano» sono una correzione sola."""
    found: list[Correction] = []
    for item in corrections:
        earlier = next((place for place, other in enumerate(found) if other.after == item.before), None)
        if earlier is None:
            found.append(item)
        else:
            found[earlier] = Correction(found[earlier].before, item.after)
    return tuple(found)


def _name_corrections(before: str, after: str) -> Iterator[Correction]:
    """Il nome del risultato corretto dal lettore della richiesta, per esempio «reporti» → «report»."""
    old, new = before.split(), after.split()
    if len(old) == len(new):
        for left, right in zip(old, new, strict=True):
            if left != right:
                yield Correction(left.strip(".,;:!?()"), right.strip(".,;:!?()"))
