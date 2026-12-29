"""Le parole di una richiesta che potrebbero essere refusi, con le alternative e quanto pesano.

I pesi sono logaritmi di probabilità, da sommare a quelli del modello linguistico: una parola usata
spesso è più probabile di una rara, e una doppia sbagliata è più probabile di due lettere sbagliate.
"""
import re
import unicodedata
from dataclasses import dataclass
from typing import Collection, Iterable, Sequence

from .lexicon import Lexicon, Neighbour, damerau, plain
from .text import COMMON_WORDS, PROTECTED

WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?")
ELISION = re.compile(r"^(?:l|un|dell|nell|all|dall|sull|quell|quest|c|d|s|m|t|v|n|qual|com|dov|cos)['\u2019]", re.IGNORECASE)
PRONOUNS = re.compile(r"^(\w{3,}?)(mi|ti|si|ci|vi|ne|lo|la|li|le|gli|melo|mela|telo|tela|celo|cela)$")
PAST = "v(?:o|i|a|amo|ate|ano)"
FUTURE = "r(?:ò|ai|à|emo|ete|anno|ei|esti|ebbe|emmo|este|ebbero)"
CONJUGATIONS = {  # desinenze regolari: il vocabolario non contiene tutte le forme
    ending: re.compile(rf"^(\w{{3,}}?)(?:{forms})$") for ending, forms in (
        ("are", rf"o|a|h?i|h?iamo|ate|ano|h?ino|a{PAST}|h?e{FUTURE}|ando|ant[ei]|abil[ei]|at[oaie]"),
        ("ere", rf"o|a|i|e|iamo|ete|ono|ano|e{PAST}|e{FUTURE}|endo|ent[ei]|ibil[ei]|ut[oaie]"),
        ("ire", rf"o|a|i|e|iamo|ite|ono|ano|isc(?:o|i|e|a|ono|ano)|i{PAST}|i{FUTURE}|endo|ent[ei]|ibil[ei]|it[oaie]"),
    )
}
DOUBLE = re.compile(r"(.)\1")
SOUNDS = [
    (re.compile(pattern), sound) for pattern, sound in (
        (r"(.)\1", r"\1"), (r"c?qu", "cu"),       # doppie, aqua, squola
        (r"gl(?=i)", "l"), (r"gn", "n"),          # consilio, compania
        (r"(?<=[cg])i(?=e)", ""), (r"(?<=n)i(?=[aeo])", ""),  # scenza, ingegniere
    )
]
# Le sigle corte non hanno vocali: «srls» non è un refuso
READABLE = re.compile(r"(?=.*[aeiouyàèéìíòóùú]|.{5})[a-zàèéìíòóùúâêîôûäëïöüçñ]+")
THERE_IS = re.compile(r"(?<![\w'\u2019])c\s+e(?![\w'\u2019])", re.IGNORECASE)  # «c e stata», non «vitamina c e d»
# «che differenza c'è tra effetto e affetto»: da lì in poi le parole sono l'argomento, non un errore
WORDS_AS_SUBJECT = re.compile(
    r"\bdiffer\w+(?:\s+\S+){0,3}?\s+(?:tra|fra|between)\b|\b(?:significa|vuol dire|sinonim\w+ di|meaning of)\b", re.IGNORECASE
)
NEAR_CODE = set("._/\\@#$%&=<>()[]{}`*+~^|")

SHORTEST = 4        # tre lettere sconosciute sono quasi sempre una sigla…
VERY_COMMON = 5.0   # …a meno che non somiglino a una parola comunissima: «cme», «come»
LONG_WORD = 6       # da qui in su si ammettono due errori, se uno è una doppia
LONGER_WORD = 7     # da qui in su due lettere qualsiasi
LONGEST_WORD = 9    # da qui in su poche parole si somigliano: si propongono anche le più rare
OPTIONS = 6         # alternative confrontate per ogni parola
MOST_DOUBTS = 14    # parole esistenti ma sospette controllate in una richiesta
RAREST = 2.4        # una parola più rara di così si propone solo se cambia una doppia o un accento
RAREST_SAME_SOUND = 1.6
COMMON_VERB = 3.0   # «spiega» in «spiegami»: sotto questa frequenza non è un verbo riconoscibile
COMMON_INFINITIVE = 2.4
GAP = 0.3           # quanto deve essere più usata l'alternativa a una parola che esiste
CONNECTING = 6.0    # articoli, preposizioni e poche altre: «non ho» attaccato è un errore, «stack blitz» un nome

# Pesi scelti su 440 refusi casuali in richieste vere, controllati su altri 322
FREQUENCY = 1.5
ONE_LETTER, TWO_LETTERS, ONE_MORE_DOUBLE = 4.0, 12.0, 3.0
KEEP_UNKNOWN = 1.0  # quanto deve convincere un'alternativa a una parola sconosciuta
KEEP_VERB = 12.0    # a una forma verbale regolare, che il vocabolario però non contiene
KEEP_KNOWN = 12.0   # e a una parola che esiste: misurato su 4.000 richieste giuste…
RARITY = 3.0        # …dove una parola rarissima vicino a una comune è quasi sempre un refuso
MOSTLY_UNKNOWN = 0.5  # oltre questa quota di parole sconosciute o quasi, forse non è una frase
BARELY_USED = 2.0
LEAST_LIKELY = -17.0  # sotto questo valore una parola non c'entra con la frase
MUCH_BETTER = 7.0

# Esistono entrambe e sono comunissime: decide solo la frase, e deve convincere almeno così
PAIRS = {
    "it": {
        "e": ("è", 3.0), "a": ("ha", 4.5), "o": ("ho", 3.0), "ai": ("hai", 3.0), "anno": ("hanno", 3.0),
        "ce": ("c'è", 3.0), "cera": ("c'era", 3.0), "da": ("dà", 3.0), "si": ("sì", 3.0), "ano": ("anno", 1.0),
    },
    "en": {
        "your": ("you're", 2.5), "you're": ("your", 2.5), "its": ("it's", 2.5), "it's": ("its", 2.5),
        "then": ("than", 2.5), "than": ("then", 2.5), "there": ("their", 2.5), "their": ("there", 2.5),
        "loose": ("lose", 2.5), "to": ("too", 2.5),
    },
}


@dataclass(frozen=True)
class Doubt:
    start: int
    end: int
    options: tuple[str, ...]
    weights: tuple[float, ...]  # vantaggio di ogni alternativa su ciò che è scritto, prima di leggere la frase
    same_sound: frozenset[str] = frozenset()  # differiscono solo per doppie o accenti
    compounds: frozenset[str] = frozenset()  # due parole piene attaccate: potrebbe essere un nome
    urgency: float = 0.0
    exists: bool = False  # la parola è giusta, ma in questa frase potrebbe volercene un'altra


def touchable(line: str, match: re.Match) -> bool:
    """Non si toccano nomi propri, sigle, codice, indirizzi e citazioni."""
    word, start, end = match.group(), match.start(), match.end()
    if start and line[start - 1] in NEAR_CODE:
        return False
    if end < len(line) and line[end] in NEAR_CODE and line[end:end + 2] != ". " and end + 1 != len(line):
        return False
    if any(span.start() <= start < span.end() for span in PROTECTED.finditer(line)):
        return False
    starts_sentence = not line[:start].strip() or line[:start].rstrip()[-1] in ".!?"
    return word.islower() or (starts_sentence and word[:1].isupper() and (len(word) == 1 or word[1:].islower()))


class DoubtFinder:
    """`names` sono parole giuste in ogni richiesta, `keep` quelle che l'utente vuole com'erano."""

    def __init__(self, lexicon: Lexicon, names: Collection[str] = (), keep: Collection[str] = ()) -> None:
        self._lexicon = lexicon
        self._names = names
        self._keep = keep

    def unknown(self, line: str, language: str) -> list[Doubt]:
        """Parole che non esistono né in italiano né in inglese, ma somigliano a una che esiste."""
        words = [match for match in self._words(line) if len(match.group()) >= SHORTEST - 1]
        strange = [match for match in words if not self._exists(match.group())]
        barely_known = len(strange) + sum(map(self._is_rare, words))
        unreadable = barely_known > max(1, MOSTLY_UNKNOWN * len(words))
        doubts = []
        for match in strange:
            elided = ELISION.match(match.group())
            prefix = elided.group() if elided else ""
            core = plain(match.group()[len(prefix):])
            if len(core) < SHORTEST - 1 or not READABLE.fullmatch(core) or not touchable(line, match):
                continue
            found = self._alternatives(core, language)
            same_sound = frozenset(prefix + word for word, _ in found if _skeleton(word) == _skeleton(core))
            if unreadable:  # potrebbero essere lettere a caso: solo doppie e accenti
                found = [(word, weight) for word, weight in found if prefix + word in same_sound]
            if found:
                keep = KEEP_VERB if self.is_verb_form(core) else KEEP_UNKNOWN
                compounds = frozenset(prefix + word for word, _ in found if self._is_compound(word))
                doubts.append(Doubt(
                    match.start(), match.end(), tuple(prefix + word for word, _ in found),
                    tuple(weight - keep for _, weight in found), same_sound, compounds,
                ))
        return doubts

    def suspicious(self, line: str, language: str) -> list[Doubt]:
        """Parole che esistono ma, con una doppia o un accento diversi, sarebbero più comuni; e le coppie."""
        subject = WORDS_AS_SUBJECT.search(line)
        limit = subject.end() if subject else len(line)
        doubts = [
            Doubt(match.start(), match.end(), ("c'è",), (-1.0,), urgency=9, exists=True)
            for match in THERE_IS.finditer(line) if language == "it" and "c e" not in self._keep
        ]
        taken = {position for doubt in doubts for position in range(doubt.start, doubt.end)}
        for match in self._words(line):
            word = plain(match.group())
            if match.start() >= limit or match.start() in taken or not touchable(line, match):
                continue
            if word in PAIRS[language]:
                other, keep = PAIRS[language][word]
                doubts.append(Doubt(match.start(), match.end(), (other,), (-keep,), urgency=9, exists=True))
                continue
            used = self._lexicon.zipf(word, language)
            if len(word) < SHORTEST - 1 or not used or word in COMMON_WORDS[language] or word in self._names:
                continue
            found = _heaviest(
                (item.word, RARITY * (item.zipf - used) - KEEP_KNOWN)
                for item in self._lexicon.neighbours(word, language, 1, max(RAREST, used + GAP))
                if _skeleton(item.word) == _skeleton(word) and not _loses_accent(word, item.word)
            )
            if found:
                doubts.append(Doubt(
                    match.start(), match.end(), tuple(item for item, _ in found), tuple(weight for _, weight in found),
                    urgency=found[0][1], exists=True,
                ))
        return sorted(doubts, key=lambda doubt: doubt.urgency, reverse=True)[:MOST_DOUBTS]

    def _words(self, line: str) -> list[re.Match]:
        return [match for match in WORD.finditer(line) if plain(match.group()) not in self._keep]

    def _exists(self, word: str) -> bool:
        core = ELISION.sub("", plain(word))
        return core in self._lexicon or core in self._names

    def _is_compound(self, word: str) -> bool:
        """Due parole piene, che insieme non sono il nome di un risultato come «sito web»."""
        parts = word.split()
        connects = any(self.frequency(part) >= CONNECTING for part in parts)
        return len(parts) > 1 and not connects and not all(part in self._names for part in parts)

    def frequency(self, word: str) -> float:
        """Quanto è usata nella lingua in cui è più comune."""
        return max(self._lexicon.zipf(word, "it"), self._lexicon.zipf(word, "en"))

    def is_verb_form(self, core: str) -> bool:
        verb = PRONOUNS.match(core)
        return (bool(verb) and self._is_verb(verb.group(1))) or self._is_conjugated(core)

    def _is_conjugated(self, word: str) -> bool:
        """Una forma regolare di un verbo che c'è nel vocabolario."""
        return any(
            self._lexicon.zipf(found.group(1) + ending, "it") >= COMMON_INFINITIVE
            for ending, forms in CONJUGATIONS.items() if (found := forms.match(word))
        )

    def _is_rare(self, match: re.Match) -> bool:
        word = plain(match.group())
        return word in self._lexicon and self.frequency(word) < BARELY_USED

    def _is_verb(self, stem: str) -> bool:
        """Il verbo dentro «velocizzarlo» o «suggeriscimi»."""
        if stem.endswith("r"):
            return self._lexicon.zipf(f"{stem}e", "it") >= COMMON_INFINITIVE
        if len(stem) < SHORTEST or not stem.endswith(("ndo", "a", "i", "te")):
            return False
        common = self._lexicon.zipf(stem, "it") >= COMMON_VERB and not stem.endswith("te")
        return common or self._is_conjugated(stem)

    def _alternatives(self, core: str, language: str) -> list[tuple[str, float]]:
        """Le parole che si voleva scrivere. I nomi dei risultati, come «report», qui sono comunissimi."""
        if len(core) < SHORTEST:
            near = self._lexicon.neighbours(core, language, 1, VERY_COMMON)
            return _heaviest((item.word, FREQUENCY * item.zipf - slip(core, item.word)) for item in near)
        limit = 2 if len(core) >= LONG_WORD else 1
        rarest = RAREST if len(core) < LONGEST_WORD else RAREST_SAME_SOUND
        found = {
            item.word: FREQUENCY * max(item.zipf, VERY_COMMON * (item.word in self._names)) - slip(core, item.word)
            for item in self._lexicon.neighbours(core, language, limit, RAREST_SAME_SOUND)
            if item.zipf >= rarest or _skeleton(item.word) == _skeleton(core)
        }
        verb = PRONOUNS.match(core) if language == "it" else None
        if verb:
            for item in self._with_pronoun(*verb.groups(), limit):
                found.setdefault(item.word, FREQUENCY * item.zipf - slip(core, item.word))
        for cut in range(2, len(core) - 1):
            parts = core[:cut], core[cut:]
            least_used = min(self._lexicon.zipf(part, language) for part in parts)
            if least_used >= 4 - 0.2 * min(*map(len, parts), 5):
                found.setdefault(" ".join(parts), FREQUENCY * least_used - ONE_LETTER)
        if len(core) < LONGER_WORD:
            found = {word: weight for word, weight in found.items() if slip(core, word) < TWO_LETTERS}
        return _heaviest(found.items())

    def _with_pronoun(self, stem: str, pronoun: str, limit: int) -> list[Neighbour]:
        """«velocizarlo» → «velocizzarlo»: si corregge il verbo e si rimette il pronome."""
        infinitive = stem.endswith("r")
        endings = "re" if infinitive else ("ndo", "a", "i")
        return [
            Neighbour((item.word[:-1] if infinitive else item.word) + pronoun, item.distance, item.zipf - 1)
            for item in self._lexicon.neighbours(f"{stem}e" if infinitive else stem, "it", limit, RAREST)
            if item.word.endswith(endings)
        ]


def slip(written: str, meant: str) -> float:
    """Quanto è raro sbagliare così. Una doppia o un accento sono gli errori più comuni."""
    left, right = _unaccented(written), _unaccented(meant)
    letters = damerau(DOUBLE.sub(r"\1", left), DOUBLE.sub(r"\1", right))
    doubles = max(0, damerau(left, right) - letters)
    if letters == 0 or _skeleton(written) == _skeleton(meant):
        return ONE_MORE_DOUBLE * max(0, doubles - 1)
    return (ONE_LETTER if letters == 1 else TWO_LETTERS) + ONE_MORE_DOUBLE * doubles


def _heaviest(options: Iterable[tuple[str, float]]) -> list[tuple[str, float]]:
    return sorted(options, key=lambda item: item[1], reverse=True)[:OPTIONS]


def _unaccented(word: str) -> str:
    return "".join(letter for letter in unicodedata.normalize("NFD", word) if not unicodedata.combining(letter))


def _loses_accent(written: str, meant: str) -> bool:
    """Nessuno aggiunge un accento per sbaglio: «giocò» non voleva essere «gioco»."""
    return written != _unaccented(written) and meant == _unaccented(meant)


def _skeleton(word: str) -> str:
    """Come suona, più o meno: senza accenti, doppie e lettere che in italiano si confondono."""
    word = _unaccented(word)
    for pattern, sound in SOUNDS:
        word = pattern.sub(sound, word)
    return word


def better(doubt: Doubt, values: Sequence[float]) -> list[tuple[str, float]]:
    """Le alternative che convincono più di ciò che è scritto, con il loro vantaggio, dalla migliore.

    Un nome in minuscolo può sembrare un refuso: se nemmeno la migliore sta bene nella frase, si lascia
    stare, a meno che ciò che è scritto non sia quasi impossibile o cambi solo una doppia.
    """
    written, *others = values
    total, word, value = max(
        (value + weight, word, value) for word, value, weight in zip(doubt.options, others, doubt.weights, strict=True)
    )
    if total <= written or not (value >= LEAST_LIKELY or value - written >= MUCH_BETTER or word in doubt.same_sound):
        return []
    totals = {word: value + weight - written for word, value, weight in zip(doubt.options, others, doubt.weights, strict=True)}
    return sorted(((word, gain) for word, gain in totals.items() if gain > 0), key=lambda item: item[1], reverse=True)
