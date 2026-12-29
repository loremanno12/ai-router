"""Le correzioni fatte dal modello remoto, ricavate confrontando la richiesta prima e dopo.

Si mostrano soltanto quelle che si possono annullare: la parola corretta compare nel prompt, e
rimettere quella di prima non tocca il resto.
"""
import re
from difflib import SequenceMatcher
from functools import partial
from typing import Collection, Iterator, NamedTuple, Sequence

from .doubts import WORD
from .lexicon import damerau, plain
from .spelling import Correction, like
from .text import COMMON_WORDS, is_shouting

SHORTEST = 3
NEAR = 12  # caratteri prima di una parola che bastano a capire se comincia una frase
SENTENCE_START = re.compile(r"(?:\A|[.!?:…]\s|\n)[\s\"“«(*•–-]{0,8}\Z")


class _Word(NamedTuple):
    text: str
    starts_sentence: bool  # lì la maiuscola è normale, non è una correzione da mostrare


def find_corrections(request: str, corrected: str, prompt: str, language: str) -> tuple[Correction, ...]:
    if is_shouting(request):  # se era tutto maiuscolo cambia ogni parola: si mostrano solo i refusi
        request, corrected, prompt = request.lower(), corrected.lower(), prompt.lower()
    before, after = _words(request), _words(corrected)
    matcher = SequenceMatcher(None, [word.text for word in before], [word.text for word in after], autojunk=False)
    found = [
        correction for tag, start, end, new_start, new_end in matcher.get_opcodes() if tag == "replace"
        for correction in _pairs(before[start:end], after[new_start:new_end])
    ]
    return tuple(dict.fromkeys(item for item in found if _can_be_undone(item, prompt, language)))


def put_back(
    prompt: str, corrections: Sequence[Correction], keep: Collection[str]
) -> tuple[str, tuple[Correction, ...]]:
    """Rimette le parole di cui l'utente ha annullato la correzione, anche dove hanno altre maiuscole.

    Se la richiesta era tutta maiuscola le correzioni sono in minuscolo, ma nel prompt c'è «Milano».
    """
    kept = set(map(plain, keep))
    remaining = []
    for item in corrections:
        if plain(item.before) in kept:
            prompt = _whole(item.after, re.IGNORECASE).sub(partial(_as_written, item), prompt)
        else:
            remaining.append(item)
    return prompt, tuple(remaining)


def _as_written(item: Correction, match: re.Match) -> str:
    """La parola di prima, con le maiuscole che in quel punto ha quella corretta."""
    found = match.group()
    if found == item.after:
        return item.before
    return item.before.upper() if found.isupper() else like(found, item.before)


def _words(text: str) -> list[_Word]:
    return [
        _Word(match.group(), SENTENCE_START.search(text, max(0, match.start() - NEAR), match.start()) is not None)
        for match in WORD.finditer(text)
    ]


def _pairs(before: Sequence[_Word], after: Sequence[_Word]) -> Iterator[Correction]:
    """Parola per parola, tenendo conto di quelle divise o unite: «sitoweb» e «sito web», «un app» e «un'app»."""
    left = right = 0
    while left < len(before) and right < len(after):
        for taken, given in ((1, 1), (1, 2), (2, 1)):
            old, new = before[left:left + taken], after[right:right + given]
            if len(old) == taken and len(new) == given and _are_alike(old, new):
                if not (new[0].starts_sentence and _is_only_a_capital(old, new)):
                    yield Correction(" ".join(word.text for word in old), " ".join(word.text for word in new))
                break
        else:
            taken = given = 1  # due parole diverse: non è una correzione
        left += taken
        right += given


def _are_alike(old: Sequence[_Word], new: Sequence[_Word]) -> bool:
    written, meant = ("".join(_letters(word.text) for word in words) for words in (old, new))
    if len(old) != len(new):
        return written == meant
    limit = max(2, len(meant) // 3)
    return damerau(written, meant, limit) <= limit


def _is_only_a_capital(old: Sequence[_Word], new: Sequence[_Word]) -> bool:
    return len(old) == len(new) == 1 and old[0].text[1:] == new[0].text[1:] and plain(old[0].text) == plain(new[0].text)


def _letters(text: str) -> str:
    return re.sub(r"[\s']", "", plain(text))


def _can_be_undone(item: Correction, prompt: str, language: str) -> bool:
    if len(item.after) < SHORTEST or plain(item.after) in COMMON_WORDS[language]:
        return False
    return bool(_whole(item.after).search(prompt))


def _whole(word: str, flags: int = 0) -> re.Pattern:
    return re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", flags)
