"""Maiuscole: inizio delle frasi, nomi propri, marchi e sigle.

Un elenco dice come si scrivono i nomi più comuni. Se la stessa parola ha anche un altro significato
(«rosa», «potenza») decide il modello linguistico leggendo la frase; così anche per le parole rare che
non sono nell'elenco. Senza modello restano i casi certi.
"""
import re
from pathlib import Path
from typing import Any, Callable, Collection, Mapping, NamedTuple, Optional

from ..core.paths import RESOURCES
from ..core.storage import read_json
from .doubts import ELISION, READABLE, WORD, DoubtFinder, touchable
from .lexicon import Lexicon, plain
from .spelling import LANGUAGES, Correction, Judge, Question, request_part
from .text import ABOUT_SPELLING, COMMON_WORDS

CAPITALS_FILE = RESOURCES / "capitals.json"

# Quanto deve convincere la maiuscola, come differenza tra logaritmi di probabilità
EXPECTED = -1.5  # dopo «signor» o un nome di persona, dove di solito c'è un cognome
UNSURE = 0.0     # per un nome dell'elenco che è anche una parola comune
UNLISTED = 6.0   # per una parola rara che non c'è: misurato su 1.700 richieste
RARE = 3.5       # frequenza sotto la quale una parola può essere un nome
SHORTEST_NAME = 4
MOST_QUESTIONS = 6
FAMILIAR = 2.5   # frequenza di una parola normale: «npm» a inizio frase resta com'è
SHORTEST_SHOUT = 3
TITLE_CASE = 0.7

STARTS = re.compile(r"(?:\A|(?<=[.!?])\s+)[\s\"“«(]*(?=[^\W\d_])")
LAST_WORD = re.compile(r"([^\W\d_]+)\.?\s*\Z")
LONE_I = re.compile(r"(?<![\w'’./-])i(?=['’](?:m|ve|ll|d)\b|[\s,!?]|\Z)")
ABOUT_CAPITALS = re.compile(
    r"(?i)\b(?:si scriv\w+|ortograf\w+|maiuscol\w*|minuscol\w*|capitali[sz]\w*|uppercase|lowercase|spell\w*)\b"
)
LIST_MARK = re.compile(r"\s*(?:[-*•–]|\d{1,2}[.)])\s")


class _Name(NamedTuple):
    start: int
    end: int
    text: str
    limit: Optional[float]  # None se è certo


def load_capitals(path: Path = CAPITALS_FILE) -> dict[str, Any]:
    return read_json(path)


def _by_lower(rows: list[str]) -> dict[str, str]:
    return {name.lower(): name for row in rows for name in row.split()}


class CapitalCorrector:
    def __init__(
        self, data: Mapping[str, Any], lexicon: Callable[[], Lexicon], judge: Optional[Judge] = None
    ) -> None:
        self._open_lexicon = lexicon
        self._judge = judge
        self.newer = frozenset(data["newer"].lower().split())  # più recenti del vocabolario: non sono refusi
        self._people = _by_lower(data["both"]["people"])
        self._sure, self._unsure = (
            {language: _by_lower(data["both"][kind]) | _by_lower(data[language][kind]) for language in LANGUAGES}
            for kind in ("always", "unsure")
        )
        for table in self._sure.values():
            table.update(self._people | _by_lower([data["newer"]]))
        self._phrases = {phrase.lower(): phrase for phrase in data["phrases"]}
        ordered = sorted(self._phrases, key=len, reverse=True)
        self._phrase = re.compile(rf"(?<![\w'’])(?:{'|'.join(map(re.escape, ordered))})(?!\w)")
        self._commands, self._abbreviations, self._before_names = (
            frozenset(data[name].split()) for name in ("commands", "abbreviations", "before_names")
        )

    def spelled(self, word: str, language: str) -> str:
        """Una parola da sola: «milano» → «Milano» se è sicuramente un nome, altrimenti com'è."""
        return self._sure[language].get(word, word)

    def correct(self, text: str, language: str, keep: Collection[str] = ()) -> tuple[str, tuple[Correction, ...]]:
        """Il testo con le maiuscole al loro posto e i nomi corretti. Solo la richiesta, non il materiale."""
        if not text.strip() or ABOUT_CAPITALS.search(text) or language not in LANGUAGES:
            return text, ()
        head = request_part(text)
        if ABOUT_SPELLING.search(head):  # «correggi questo testo: …»: dai due punti in poi non si tocca
            head = re.split(r"[:\n]", head, maxsplit=1)[0]
        keep = frozenset(map(plain, keep))
        finder = DoubtFinder(self._open_lexicon())
        log: list[Correction] = []
        lines: list[str] = []
        for line in head.split("\n"):
            follows = lines and lines[-1].strip() and lines[-1].rstrip()[-1] not in ".!?:"
            lines.append(self._line(line, language, finder, keep, log, bool(follows)) if line.strip() else line)
        return "\n".join(lines) + text[len(head):], tuple(log)

    def _line(
        self, line: str, language: str, finder: DoubtFinder, keep: Collection[str],
        log: list[Correction], is_continued: bool,
    ) -> str:
        calm = _calm(line, language)
        sure, doubtful = self._names(calm, language, finder, keep)
        starts = self._sentence_starts(calm, language, finder, keep, is_continued)
        # Il modello legge la frase con le maiuscole già sicure: tutta in minuscolo ne vorrebbe di meno
        names = sorted(sure + self._confirmed(_capitalised(calm, sure, starts), language, doubtful))
        if calm == line:  # se era tutto maiuscolo cambia ogni parola: non c'è un elenco da mostrare
            log.extend(Correction(calm[name.start:name.end], name.text) for name in names)
        return _capitalised(calm, names, starts)

    def _names(
        self, line: str, language: str, finder: DoubtFinder, keep: Collection[str]
    ) -> tuple[list[_Name], list[_Name]]:
        """I nomi certi e quelli su cui deve decidere il modello."""
        found = [
            _Name(match.start(), match.end(), self._phrases[match.group()], None)
            for match in self._phrase.finditer(line)
            if match.group() not in keep and touchable(line, WORD.match(line, match.start()))
        ]
        taken = {position for name in found for position in range(name.start, name.end)}
        if language == "en" and "i" not in keep:
            taken.update(match.start() for match in LONE_I.finditer(line))
        doubtful = []
        for match in WORD.finditer(line):
            if match.start() in taken or not match.group().islower() or not touchable(line, match):
                continue
            elided = ELISION.match(match.group())
            start = match.start() + (elided.end() if elided else 0)
            word = line[start:match.end()]
            if not word or word in keep or plain(match.group()) in keep:
                continue
            if word in self._sure[language]:
                found.append(_Name(start, match.end(), self._sure[language][word], None))
                continue
            before = LAST_WORD.search(line[:start])
            previous = before.group(1).lower() if before else ""
            limit = None
            if previous in self._before_names or previous in self._people:
                limit = EXPECTED if word not in COMMON_WORDS[language] else None
            elif word in self._unsure[language]:
                limit = UNSURE
            elif word not in COMMON_WORDS[language] and self._may_be_a_name(word, finder):
                limit = UNLISTED
            if limit is not None:
                name = self._unsure[language].get(word) or word.capitalize()
                doubtful.append(_Name(start, match.end(), name, limit))
        return found, doubtful

    def _confirmed(self, line: str, language: str, doubtful: list[_Name]) -> list[_Name]:
        """I nomi dubbi che, letta la frase, vogliono davvero la maiuscola."""
        waiting = sorted(sorted(doubtful, key=lambda name: name.limit)[:MOST_QUESTIONS])
        confirmed: list[_Name] = []
        while waiting and self._judge is not None:
            scores = self._judge([
                Question(line[:name.start], (name.text.lower(), name.text), line[name.end:]) for name in waiting
            ], language)
            found = [name for name, (small, capital) in zip(waiting, scores, strict=True) if capital - small > name.limit]
            confirmed += found
            # Un nome riconosciuto aiuta gli altri: «viola e Angelo» diventa «Viola e Angelo»
            waiting = [name for name in waiting if name not in found and name.limit < UNLISTED] if found else []
            line = _capitalised(line, found, [])
        return confirmed

    @staticmethod
    def _may_be_a_name(word: str, finder: DoubtFinder) -> bool:
        return (
            len(word) >= SHORTEST_NAME and bool(READABLE.fullmatch(word))
            and 0 < finder.frequency(word) < RARE and not finder.is_verb_form(word)  # 0: forse è un refuso
        )

    def _sentence_starts(
        self, line: str, language: str, finder: DoubtFinder, keep: Collection[str], is_continued: bool
    ) -> list[int]:
        found = [match.start() for match in LONE_I.finditer(line)] if language == "en" and "i" not in keep else []
        for match in STARTS.finditer(line):
            word = WORD.match(line, match.end())
            before = LAST_WORD.search(line[:match.start()])
            if match.start() == 0:
                if is_continued or LIST_MARK.match(line):
                    continue
            elif line[:match.start()].endswith("..") or (before and self._is_abbreviation(before.group(1))):
                continue
            text = plain(word.group())
            is_familiar = text in COMMON_WORDS[language] or finder.frequency(ELISION.sub("", text) or text) >= FAMILIAR
            if text in keep or text in self._commands or not is_familiar:
                continue
            if word.group().islower() and touchable(line, word):
                found.append(word.start())
        return found

    def _is_abbreviation(self, word: str) -> bool:
        return len(word) == 1 or word.lower() in self._abbreviations


def _capitalised(line: str, names: list[_Name], starts: list[int]) -> str:
    result = list(line)
    for name in names:
        result[name.start:name.end] = name.text
    for start in set(starts).difference(name.start for name in names):  # «iPhone» resta così anche a inizio frase
        result[start] = result[start].upper()
    return "".join(result)


def _calm(line: str, language: str) -> str:
    """«CREA UN SITO» e «Crea Un Sito Per La Mia Azienda» tornano in minuscolo."""
    words = WORD.findall(line)
    if len(words) < SHORTEST_SHOUT:
        return line
    if line.isupper():
        return line.lower()
    capitals = [word for word in words[1:] if word[:1].isupper() and (len(word) == 1 or word[1:].islower())]
    small_words = sum(plain(word) in COMMON_WORDS[language] for word in capitals)
    if small_words < 2 or len(capitals) < TITLE_CASE * (len(words) - 1):
        return line
    return WORD.sub(lambda match: match.group() if match.group()[1:].lower() != match.group()[1:] else match.group().lower(), line)
