"""Refusi: il vocabolario trova le parole dubbie, il modello linguistico sceglie in base alla frase.

Il modello non scrive nulla. Riceve la frase con una parola nascosta e dice quanto è probabile
ciascuna alternativa: non può aggiungere, togliere o tradurre parole, né rispondere alla richiesta
invece di correggerla. Se manca, restano le correzioni in cui il vocabolario non ha dubbi.
"""
import re
import time
from dataclasses import dataclass
from typing import Callable, Collection, NamedTuple, Optional, Sequence

from .doubts import WORD, Doubt, DoubtFinder, best, touchable
from .lexicon import Lexicon, plain
from .text import ABOUT_SPELLING, looks_like_code

VOWEL = "aeiouàèéìòù"
LOST_APOSTROPHE = re.compile(
    rf"(?<![\w'\u2019])(?:((?:de|ne|a|da|su|que)ll|l|d)\s+(?=[{VOWEL}]\w{{2}})|(c)\s+(?=(?:è|era|erano)\b))", re.IGNORECASE
)
ARTICLE = re.compile(rf"(?<![\w'\u2019])(un)\s+(?=([{VOWEL}]\w{{2,}}))", re.IGNORECASE)
GLUED_VERB = re.compile(rf"(?<![\w'\u2019])e['\u2019](?=[^\W\d_{VOWEL}h]\w)", re.IGNORECASE)
LANGUAGES = ("it", "en")
REQUEST_CHARS = 600   # oltre, di solito, c'è il materiale incollato: non si tocca
PATIENCE = 5.0        # secondi: su una scheda lenta, poi decide il solo vocabolario
CLEAR_LEAD = 1.5      # senza modello: vantaggio minimo sulla seconda alternativa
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


class SpellingCorrector:
    def __init__(
        self, lexicon: Callable[[], Lexicon], judge: Optional[Judge] = None, names: Collection[str] = (),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._open_lexicon = lexicon
        self._judge = judge
        self._names = frozenset(map(plain, names))
        self._clock = clock

    def correct(self, text: str, language: str, keep: Collection[str] = ()) -> tuple[str, tuple[Correction, ...]]:
        """Il testo corretto e l'elenco delle correzioni. Solo la richiesta, non il materiale.

        `keep` sono le parole di cui l'utente ha annullato la correzione.
        """
        if not text.strip() or ABOUT_SPELLING.search(text) or language not in LANGUAGES:
            return text, ()
        head = request_part(text)
        keep = frozenset(map(plain, keep))
        finder = DoubtFinder(self._open_lexicon(), self._names, keep)
        deadline = self._clock() + PATIENCE
        log: list[Correction] = []
        lines = [
            self._line(line, language, finder, keep, log, deadline) if line.strip() else line
            for line in head.split("\n")
        ]
        return "\n".join(lines) + text[len(head):], tuple(log)

    def _line(
        self, line: str, language: str, finder: DoubtFinder, keep: Collection[str],
        log: list[Correction], deadline: float,
    ) -> str:
        if line.isupper() and " " in line.strip():  # tutto maiuscolo: si corregge in minuscolo
            quiet: list[Correction] = []
            result = self._line(line.lower(), language, finder, keep, quiet, deadline)
            log.extend(Correction(item.before.upper(), item.after.upper()) for item in quiet)
            return result.upper() if quiet else line
        if language == "it":
            line = _apply(line, _apostrophes(line, keep), log)
        # Prima le parole che non esistono, una alla volta: la frase già corretta aiuta le successive
        unknown = finder.unknown(line, language)
        line = _apply(line, self._settle(line, [[doubt] for doubt in unknown], language, deadline), log)
        if self._judge is None or self._clock() > deadline:
            return line
        line = _apply(line, self._settle(line, [finder.suspicious(line, language)], language, deadline), log)
        return _apply(line, self._feminine_articles(line), log) if language == "it" and "un" not in keep else line

    def _settle(
        self, line: str, groups: Sequence[Sequence[Doubt]], language: str, deadline: float
    ) -> list[Change]:
        """Sceglie un gruppo di parole dubbie alla volta. Al secondo giro ognuna vede le altre corrette."""
        chosen: dict[Doubt, str] = {}
        for _ in range(2):
            before = dict(chosen)
            for group in filter(None, groups):
                if self._judge is None or self._clock() > deadline:
                    chosen = {doubt: doubt.options[0] for doubt in group if _stands_out(doubt)} | chosen
                    continue
                changes = [(doubt.start, doubt.end, word) for doubt, word in chosen.items()]
                scores = self._judge([_question(line, doubt, changes) for doubt in group], language)
                for doubt, values in zip(group, scores, strict=True):
                    word = best(doubt, values)
                    chosen = {other: name for other, name in chosen.items() if other != doubt} | ({doubt: word} if word else {})
            if chosen == before or sum(map(len, groups)) < 2:
                break
        return [(doubt.start, doubt.end, word) for doubt, word in chosen.items()]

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
        if looks_like_code(line):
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


def _stands_out(doubt: Doubt) -> bool:
    """Senza modello si corregge solo se c'è un'alternativa sola, o una molto più probabile."""
    first, second = (*doubt.weights, float("-inf"))[:2]
    return first > 0 and first - second >= CLEAR_LEAD


def _apply(line: str, changes: Sequence[Change], log: Optional[list[Correction]] = None) -> str:
    applied = []
    for start, end, after in sorted(changes, reverse=True):
        before = line[start:end]
        if before[:1].isupper():
            after = after[:1].upper() + after[1:]
        if after != before:
            line = line[:start] + after + line[end:]
            applied.append(Correction(before.strip(), after.strip()))
    if log is not None:
        log.extend(reversed(applied))
    return line
