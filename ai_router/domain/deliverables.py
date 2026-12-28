"""Riconosce il risultato richiesto e quello eventualmente descritto in un meta-prompt."""
import re
from functools import partial
from itertools import islice
from typing import Any, Callable, Iterator, Mapping, NamedTuple, Optional, Sequence

from . import grammar
from .grammar import PROMPT, is_typo
from .kinds import DELIVERABLES_FILE, Kind, Reading, Wanted, load_deliverables
from .text import ABOUT_SPELLING, PROTECTED, looks_like_code

__all__ = ["DELIVERABLES_FILE", "DeliverableReader", "Kind", "Reading", "Wanted", "load_deliverables"]


class _Noun(NamedTuple):
    kind: Kind
    first: int  # dove comincia il gruppo di parole che lo precede: "a research report" prompt
    start: int
    end: int
    stands_alone: bool


class DeliverableReader:
    """`is_word` dice se una parola esiste: si corregge solo ciò che non è una parola."""

    def __init__(self, data: Mapping[str, Any], is_word: Callable[[str], bool]):
        self.kinds = {kind["id"]: Kind.read(kind) for kind in data["kinds"]}
        self._is_word = is_word
        self._operations = [
            (re.compile(kind.data["operation"], re.IGNORECASE), kind)
            for kind in self.kinds.values() if "operation" in kind.data
        ]
        self._names = {
            tuple(grammar.WORD.findall(name.lower())): self.kinds[kind["id"]]
            for kind in data["kinds"]
            for name in kind["words"]
        }
        self._longest_name = max(map(len, self._names))
        # Parole che compongono i nomi di ogni risultato: servono a riconoscere le correzioni utili
        self._name_words = {
            kind["id"]: frozenset(word for name in kind["words"] for word in grammar.WORD.findall(name.lower()))
            for kind in data["kinds"]
        }
        self._vocabulary = sorted({word for name in self._names for word in name if len(word) >= grammar.SHORTEST_TYPO})

    def read(self, request: str, language: str) -> Reading:
        if not request.strip() or grammar.PROTECTED_START.match(request):
            return Reading(None, request)
        lead = grammar.LEAD.match(request)
        if not lead["verb"]:
            for operation, kind in self._operations:
                match = operation.match(request, lead.end())
                if match:
                    return Reading(Wanted(kind, request[match.end():]), request)
            if grammar.TRANSFORM.match(request, lead.end()) or grammar.QUESTION_START.match(request, lead.end()):
                return Reading(None, request)
        reading = Reading(self._read(request, language), request)
        if ABOUT_SPELLING.search(request) or looks_like_code(request.partition("\n")[0]):
            return reading
        for _ in range(grammar.MOST_TYPOS):
            better = next(self._better_readings(reading, language), None)
            if better is None:
                break
            reading = better
        return reading

    def _better_readings(self, reading: Reading, language: str) -> Iterator[Reading]:
        """Un errore di battitura può nascondere il risultato oppure la sua forma più precisa."""
        wanted = reading.wanted
        lacks_name = wanted is None or (wanted.kind.id == PROMPT and wanted.inside is None)
        for request, word in self._corrections(reading.request):
            corrected = self._read(request, language)
            if corrected is None:
                continue
            if lacks_name:
                if wanted is None or corrected.inside:
                    yield Reading(corrected, request)
            elif self._is_more_precise(wanted, corrected, word):
                yield Reading(corrected, request)

    def _is_more_precise(self, wanted: Wanted, corrected: Wanted, word: str) -> bool:
        """"Piano di allenamendo" era un piano qualsiasi: corretto diventa un piano di allenamento."""
        if (wanted.inside is None) != (corrected.inside is None):
            return False
        before, after = (wanted.inside or wanted).kind, (corrected.inside or corrected).kind
        return (
            after.id != before.id
            and word in self._name_words[after.id]
            and word not in self._name_words[before.id]
        )

    def _read(self, request: str, language: str) -> Optional[Wanted]:
        starts = grammar._sentence_starts(request)
        context = grammar.CONTEXT_END.search(request, 0, min(120, starts[1] if len(starts) > 1 else len(request)))
        if context and not PROTECTED.search(request[:context.end()]):
            starts.insert(1, context.end())
        for start in starts:
            if start and (grammar.PROTECTED_START.match(request[start:]) or "```" in request[:start]):
                break
            wanted = self._read_sentence(request, start, language)
            if wanted:
                return wanted if wanted.kind.fits(request) else None
        for kind in self.kinds.values():
            if kind.pattern and kind.pattern.search(request) and kind.fits(request):
                return Wanted(kind, request)
        return None

    def _read_sentence(self, request: str, start: int, language: str) -> Optional[Wanted]:
        lead = grammar.LEAD.match(request, start)
        verb, wish = lead["verb"], lead["wish"]
        position = lead.end()
        if grammar.PROTECTED_START.match(request[position:]):
            return None
        someone = grammar.TO_SOMEONE.match(request, position) if verb else None
        if not (verb or wish) and (start > 0 or not self._can_be_bare(request)):
            return None
        if not verb and re.match(r"(?i)(?:miglior\w+|modific\w+|improve|change)\b", request[position:]):
            return None
        noun = self._find_noun(
            request,
            someone.end() if someone else position,
            language,
            spare_words=None if verb or language == "en" else 1,
        )
        if noun is None or not (verb or wish or noun.stands_alone):
            return None

        kind, details = noun.kind, (someone[0] if someone else "") + request[noun.end:]
        if verb and grammar.WRITING_VERB.match(verb) and kind.board:
            # "Scrivi un volantino" chiede le parole, "crea un volantino" l'immagine
            kind = self.kinds["screenplay" if kind.board.startswith("video") else "ad_copy"]
        if kind.id == PROMPT:
            return Wanted(kind, details, self._read_inside(request, noun, language))
        if kind.leads_to:
            inside = self._find_after(request, grammar._after(grammar.BEFORE_PURPOSE, request, noun.end), language)
            if inside and inside.kind.id in kind.leads_to:
                return inside
        return Wanted(kind, details)

    @staticmethod
    def _can_be_bare(request: str) -> bool:
        if "?" in request or grammar.NOT_A_WISH.search(request):
            return False
        return len(grammar.WORD.findall(request)) <= grammar.LONGEST_BARE_REQUEST

    def _read_inside(self, request: str, prompt: _Noun, language: str) -> Optional[Wanted]:
        """Che cosa dovrà creare il prompt richiesto."""
        inside = self._find_after(request, prompt.end, language)
        if inside:
            return inside
        before = self._find_noun(request[: prompt.start], prompt.first, language, spare_words=None)
        if before and before.kind.id != PROMPT:  # "a research report prompt"
            return Wanted(before.kind, request[prompt.end:])
        for tool, kind in ((grammar.VIDEO_TOOL, "video"), (grammar.IMAGE_TOOL, "image")):
            if tool.search(request):
                return Wanted(self.kinds[kind], tool.sub("", request[prompt.end:]))
        return None

    def _find_after(self, request: str, position: int, language: str) -> Optional[Wanted]:
        start = grammar.INSIDE.match(request, position).end()
        if grammar.TRANSFORM.match(request, start) or grammar.QUESTION_START.match(request, start):
            return None
        noun = self._find_noun(request, start, language, spare_words=2)
        if noun is None or noun.kind.id == PROMPT:
            return None
        return Wanted(noun.kind, request[noun.end:])

    def _find_noun(
        self, request: str, position: int, language: str, spare_words: Optional[int]
    ) -> Optional[_Noun]:
        """Il nome del risultato, cioè la testa del gruppo di parole che comincia in `position`."""
        words = [
            (match[0].lower(), match.start(), match.end())
            for match in islice(grammar.WORD.finditer(request, position), 16)
        ]
        index = grammar._skip(words, 0, grammar.DETERMINERS)
        while index + 1 < len(words) and words[index][0] in grammar.DRAFTS and words[index + 1][0] in grammar.OF:
            index = grammar._skip(words, index + 2, grammar.DETERMINERS)  # "la bozza di un contratto" è un contratto
        about_wording = index + 1 < len(words) and words[index][0] in grammar.WORDING and words[index + 1][0] in grammar.OF
        if about_wording and not self._name_at(words, index):
            index = grammar._skip(words, index + 2, grammar.DETERMINERS)

        found = []
        most = grammar.SPARE_WORDS[language] if spare_words is None else spare_words
        for place in range(index, min(index + most + 1, len(words))):
            if place > index:
                previous_end, start = words[place - 1][2], words[place][1]
                is_over = words[place][0] in grammar.STOPS[language] or words[place][0] in grammar.DETERMINERS
                if is_over or grammar.BREAK.search(request, previous_end, start):
                    break
            length = self._name_at(words, place)
            if length:
                found.append((place, length))
        if not found:
            return None
        if language == "it":
            place, length = found[0]
        else:
            place, length = max(found, key=lambda item: (sum(item), item[1]))
        kind = self._names[tuple(word for word, _, _ in words[place:place + length])]
        if about_wording and (kind.board or kind.id == "website"):
            kind = self.kinds["ad_copy"]  # "il testo per un volantino"
        # La preposizione di "nomi per" appartiene ai dettagli
        last = length - 1 if length > 1 and words[place + length - 1][0] in grammar.OF else length
        end = words[place + last - 1][2]
        # "Lettera di dimissioni" si capisce da sola, "lettera" no; "Email: ..." è un testo incollato
        stands_alone = (kind.stands_alone or length > 1) and not request[end:].lstrip().startswith(":")
        return _Noun(kind, words[index][1], words[place][1], end, stands_alone)

    def _name_at(self, words: list[tuple[str, int, int]], place: int) -> int:
        """Quante parole, da qui, formano il nome di un risultato. Vince il nome più lungo."""
        for length in range(min(self._longest_name, len(words) - place), 0, -1):
            if tuple(word for word, _, _ in words[place:place + length]) in self._names:
                return length
        return 0

    def _corrections(self, request: str) -> Iterator[tuple[str, str]]:
        """La richiesta con una parola corretta, e quella parola: prima il verbo, poi i nomi."""
        lead = grammar.LEAD.match(request)
        first = grammar.WORD.search(request)
        follower = grammar.WORD.search(request, first.end()) if first else None
        if follower and follower[0].lower() in grammar.DETERMINERS and not (lead["verb"] or lead["wish"]):
            for corrected, word in self._corrected(request, first, grammar.CREATING_WORDS):
                yield corrected, word
                yield from self._corrections(corrected)
        # Solo la testa della richiesta. Non correggere materiale, titoli, URL né altre frasi.
        head = grammar.SENTENCE_END.split(request, maxsplit=1)[0]
        protected = PROTECTED.search(head)
        if protected:
            head = head[:protected.start()]
        for match in islice(grammar.WORD.finditer(head), grammar.LONGEST_BARE_REQUEST):
            if len(match[0]) >= grammar.SHORTEST_TYPO and (match[0].islower() or match.start() == 0):
                yield from self._corrected(request, match, self._vocabulary)

    def _corrected(self, request: str, match: re.Match, known: Sequence[str]) -> Iterator[tuple[str, str]]:
        word = match[0].lower()
        if word in known or self._is_word(word):
            return
        # Tra "article" e "articolo", per "articlo", vince quella che finisce allo stesso modo
        options = sorted(filter(partial(is_typo, word), known), key=lambda right: right[-1] != word[-1])
        for right in options:
            written = right.capitalize() if match[0][0].isupper() else right
            yield request[: match.start()] + written + request[match.end():], right
