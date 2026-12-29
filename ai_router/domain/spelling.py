"""Refusi: il vocabolario trova le parole dubbie, il modello linguistico sceglie in base alla frase.

Il modello non scrive nulla. Riceve la frase con una parola nascosta e dice quanto è probabile
ciascuna alternativa: non può aggiungere, togliere o tradurre parole, né rispondere alla richiesta
invece di correggerla. Se manca, restano le correzioni in cui il vocabolario non ha dubbi.

Una parola sconosciuta può essere un refuso oppure un nome: si corregge solo quando è sicuro (vedi
`certainty.py`), altrimenti resta com'è e l'alternativa si propone a chi scrive.
"""
import re
import time
from dataclasses import dataclass, field, replace
from typing import Callable, Collection, Mapping, NamedTuple, Optional, Sequence

from .certainty import Suggestion, Verdict, judged, unread
from .doubts import WORD, Doubt, DoubtFinder, touchable
from .lexicon import Lexicon, plain
from .text import ABOUT_SPELLING, is_code_line

VOWEL = "aeiouàèéìòù"
LOST_APOSTROPHE = re.compile(
    rf"(?<![\w'\u2019])(?:((?:de|ne|a|da|su|que)ll|l|d)\s+(?=[{VOWEL}]\w{{2}})|(c)\s+(?=(?:è|era|erano)\b))", re.IGNORECASE
)
ARTICLE = re.compile(rf"(?<![\w'\u2019])(un)\s+(?=([{VOWEL}]\w{{2,}}))", re.IGNORECASE)
GLUED_VERB = re.compile(rf"(?<![\w'\u2019])e['\u2019](?=[^\W\d_{VOWEL}h]\w)", re.IGNORECASE)
LANGUAGES = ("it", "en")
REQUEST_CHARS = 600   # oltre, di solito, c'è il materiale incollato: non si tocca
PATIENCE = 5.0        # secondi: su una scheda lenta, poi decide il solo vocabolario
CLEARLY_FEMININE = 1.0  # soglia provata su 230 «un» e «un'» presi da testi giusti
FEMININE = frozenset("altra ampia antica app ennesima idea intera ottima unica".split())


class Question(NamedTuple):
    """Una frase con un posto vuoto e le parole che potrebbero starci."""

    before: str
    options: tuple[str, ...]
    after: str


Judge = Callable[[Sequence[Question], str], Optional[Sequence[Sequence[float]]]]
Change = tuple[int, int, str]


@dataclass(frozen=True)
class Correction:
    before: str
    after: str

    def to_dict(self) -> dict[str, str]:
        return {"from": self.before, "to": self.after}


class Checked(NamedTuple):
    """Il testo corretto, che cosa è cambiato e che cosa decide chi scrive."""

    text: str
    corrections: tuple[Correction, ...] = ()
    suggestions: tuple[Suggestion, ...] = ()


@dataclass
class _Job:
    """Una richiesta da correggere: ciò che ha deciso chi scrive e ciò che si trova strada facendo."""

    language: str
    finder: DoubtFinder
    keep: Collection[str]
    accept: Mapping[str, str]
    deadline: float
    corrections: list[Correction] = field(default_factory=list)
    suggestions: list[Suggestion] = field(default_factory=list)


class SpellingCorrector:
    def __init__(
        self, lexicon: Callable[[], Lexicon], judge: Optional[Judge] = None, names: Collection[str] = (),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._open_lexicon = lexicon
        self._judge = judge
        self._names = frozenset(map(plain, names))
        self._clock = clock

    def correct(
        self, text: str, language: str, keep: Collection[str] = (), accept: Optional[Mapping[str, str]] = None
    ) -> Checked:
        """Il testo corretto, le correzioni e le parole da far controllare. Solo la richiesta, non il materiale.

        `keep` sono le parole di cui l'utente ha annullato la correzione, `accept` quelle proposte che ha
        scelto: com'era scritta -> come va scritta.
        """
        if not text.strip() or ABOUT_SPELLING.search(text) or language not in LANGUAGES:
            return Checked(text)
        head = request_part(text)
        keep = frozenset(map(plain, keep))
        job = _Job(
            language, DoubtFinder(self._open_lexicon(), self._names, keep), keep,
            {plain(word): plain(choice) for word, choice in (accept or {}).items()}, self._clock() + PATIENCE,
        )
        lines = [self._line(line, job) if line.strip() else line for line in head.split("\n")]
        return Checked("\n".join(lines) + text[len(head):], tuple(job.corrections), tuple(dict.fromkeys(job.suggestions)))

    def _line(self, line: str, job: _Job) -> str:
        if line.isupper() and " " in line.strip():  # tutto maiuscolo: si corregge in minuscolo
            quiet = replace(job, corrections=[], suggestions=[])
            result = self._line(line.lower(), quiet)
            job.corrections += [Correction(item.before.upper(), item.after.upper()) for item in quiet.corrections]
            job.suggestions += [Suggestion(item.word.upper(), tuple(map(str.upper, item.options))) for item in quiet.suggestions]
            return result.upper() if quiet.corrections else line
        if job.language == "it":
            line = _apply(line, _apostrophes(line, job.keep), job.corrections)
        # Prima le parole che non esistono, una alla volta: la frase già corretta aiuta le successive
        unknown = job.finder.unknown(line, job.language)
        line = _apply(line, self._settle(line, [[doubt] for doubt in unknown], job), job.corrections)
        if self._judge is None or self._clock() > job.deadline:
            return line
        line = _apply(line, self._settle(line, [job.finder.suspicious(line, job.language)], job), job.corrections)
        return _apply(line, self._feminine_articles(line), job.corrections) if job.language == "it" and "un" not in job.keep else line

    def _settle(self, line: str, groups: Sequence[Sequence[Doubt]], job: _Job) -> list[Change]:
        """Le correzioni sicure; quelle da proporre finiscono in `job`.

        Decide un gruppo di parole dubbie alla volta. Al secondo giro ognuna vede le altre corrette.
        """
        accepted = {
            doubt: Verdict((choice,), True) for group in groups for doubt in group
            if (choice := job.accept.get(plain(line[doubt.start:doubt.end]))) in doubt.options
        }
        open_groups = [[doubt for doubt in group if doubt not in accepted] for group in groups]
        verdicts = dict(accepted)
        for _ in range(2):
            before = dict(verdicts)
            for group in filter(None, open_groups):
                if self._judge is None or self._clock() > job.deadline:
                    verdicts = {doubt: unread(doubt, line[doubt.start:doubt.end]) for doubt in group} | verdicts
                    continue
                changes = [(doubt.start, doubt.end, verdict.options[0]) for doubt, verdict in verdicts.items() if verdict.options]
                scores = self._judge([_question(line, doubt, changes) for doubt in group], job.language)
                for doubt, values in zip(group, scores, strict=True):
                    verdicts[doubt] = judged(doubt, line[doubt.start:doubt.end], values)
            if verdicts == before or sum(map(len, groups)) < 2:
                break
        for doubt, verdict in sorted(verdicts.items(), key=lambda item: item[0].start):
            if verdict.options and not verdict.is_sure:
                written = line[doubt.start:doubt.end]
                job.suggestions.append(Suggestion(written, tuple(_like(written, option) for option in verdict.options)))
        return [(doubt.start, doubt.end, verdict.options[0]) for doubt, verdict in verdicts.items() if verdict.is_sure]

    def _feminine_articles(self, line: str) -> list[Change]:
        """«un idea» → «un'idea». Il genere si sente: «una grande idea», non «un grande idea»."""
        found = [match for match in ARTICLE.finditer(line) if touchable(line, WORD.match(line, match.start()))]
        if not found:
            return []
        scores = self._judge([
            Question(line[:match.start()], ("un", "una"), f" grande {line[match.end():]}") for match in found
        ], "it")
        return [
            (match.start(), match.end(), f"{match.group(1)}'")
            for match, (masculine, feminine) in zip(found, scores, strict=True)
            if feminine - CLEARLY_FEMININE > masculine or match.group(2).lower() in FEMININE
        ]


def _question(line: str, doubt: Doubt, changes: Sequence[Change]) -> Question:
    """Il posto della parola dubbia, con le altre parole come sono state scelte finora."""
    left = [change for change in changes if change[1] <= doubt.start]
    right = [(start - doubt.end, end - doubt.end, word) for start, end, word in changes if start >= doubt.end]
    options = (line[doubt.start:doubt.end], *doubt.options)
    return Question(_apply(line[:doubt.start], left), options, _apply(line[doubt.end:], right))


def request_part(text: str) -> str:
    """Il primo paragrafo, senza codice: lì di solito c'è la richiesta."""
    cut = len(text)
    for pattern in (r"\n\s*\n", r"```"):
        found = re.search(pattern, text)
        if found:
            cut = min(cut, found.start())
    head = text[:min(cut, REQUEST_CHARS)]
    if cut > REQUEST_CHARS:
        head = head[: head.rfind(" ") + 1] if " " in head else ""
    lines = head.split("\n")
    for number, line in enumerate(lines):
        if is_code_line(line):
            return "\n".join(lines[:number])
    return head


def _apostrophes(line: str, keep: Collection[str]) -> list[Change]:
    """«dell orrore» → «dell'orrore» ed «e'stato» → «è stato»: non c'è un'altra lettura."""
    lost = [(match, f"{match.group(1) or match.group(2)}'") for match in LOST_APOSTROPHE.finditer(line)]
    verb = [(match, "è ") for match in GLUED_VERB.finditer(line)]
    return [
        (match.start(), match.end(), after) for match, after in lost + verb
        if plain(match.group().strip()) not in keep and touchable(line, WORD.match(line, match.start()))
    ]


def _like(written: str, word: str) -> str:
    """Con l'iniziale maiuscola, se ce l'aveva la parola scritta."""
    return word[:1].upper() + word[1:] if written[:1].isupper() else word


def _apply(line: str, changes: Sequence[Change], log: Optional[list[Correction]] = None) -> str:
    applied = []
    for start, end, after in sorted(changes, reverse=True):
        before = line[start:end]
        after = _like(before, after)
        if after != before:
            line = line[:start] + after + line[end:]
            applied.append(Correction(before.strip(), after.strip()))
    if log is not None:
        log.extend(reversed(applied))
    return line
