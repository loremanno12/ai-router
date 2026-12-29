"""Quanto è sicura una correzione: quelle certe si fanno, quelle dubbie si propongono, i nomi si lasciano stare.

«Proxmox» non è un refuso di «promo», ma il vocabolario non può saperlo. Le soglie separano i refusi dai
nomi: scelte su 700 refusi casuali e 165 nomi, poi provate su altri. Le misure sono in docs/COME_FUNZIONA.md.
"""
from dataclasses import dataclass
from typing import NamedTuple, Sequence

from .doubts import ELISION, ONE_LETTER, TWO_LETTERS, Doubt, better, slip
from .lexicon import plain

# Vantaggio di un'alternativa su ciò che è scritto, come differenza tra logaritmi di probabilità
SURE = 14.0              # se cambia una lettera
SURE_LONG = 9.0          # se cambia una lettera in una parola lunga, che somiglia a poche altre
SURE_SPACE = 11.0        # se manca uno spazio: «nonho», ma «unraid» è un nome
SURE_MORE = 20.0         # se ne cambiano di più
SURE_SAME_SOUND = 4.0    # se cambia solo una doppia o un accento
CLEAR_GAP = 4.0          # e quanto deve staccare la seconda alternativa
CLEAR_GAP_SHORT = 6.0    # in una parola corta, che somiglia a molte: «mtuo» è «muto» o «mutuo»?
SHORT_WORD, LONG_WORD = 4, 8  # lettere
WORTH_ASKING = 8.0       # sotto, con due lettere diverse, è quasi sempre un nome: non si chiede niente
MOST_PROPOSED = 2        # quando c'è un dubbio, nove volte su dieci la parola giusta è fra le prime due

# Senza modello linguistico contano solo la frequenza e il tipo di errore
CLEAR_LEAD = 1.5         # vantaggio minimo sulla seconda alternativa, per una doppia o un accento
CLEAR_LEAD_LETTER = 3.0  # per una lettera, e solo in una parola lunga


class Verdict(NamedTuple):
    """Che cosa fare di una parola dubbia. Senza alternative resta com'è."""

    options: tuple[str, ...] = ()  # dalla più convincente
    is_sure: bool = False


@dataclass(frozen=True)
class Suggestion:
    """Una parola forse sbagliata, che resta com'è finché chi scrive non sceglie un'alternativa."""

    word: str
    options: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {"from": self.word, "to": list(self.options)}


def judged(doubt: Doubt, written: str, values: Sequence[float]) -> Verdict:
    """Decide con i voti del modello linguistico, che ha letto la frase."""
    found = better(doubt, values)
    if not found:
        return Verdict()
    word, gain = found[0]
    if doubt.exists:  # per le parole che esistono il vantaggio richiesto è già alto
        return Verdict((word,), True)
    mistake, letters = slip(plain(written), word), _letters(written)
    if word in doubt.same_sound:
        needed = SURE_SAME_SOUND
    elif " " in word:
        needed = SURE_SPACE
    elif mistake <= ONE_LETTER:
        needed = SURE_LONG if letters >= LONG_WORD else SURE
    elif mistake >= TWO_LETTERS and gain < WORTH_ASKING:
        return Verdict()
    else:
        needed = SURE_MORE
    gap = CLEAR_GAP_SHORT if letters <= SHORT_WORD else CLEAR_GAP
    close = tuple(option for option, value in found if gain - value < gap)
    is_sure = gain >= needed and len(close) == 1 and word not in doubt.compounds
    return Verdict(close[:MOST_PROPOSED], is_sure)


def _letters(written: str) -> int:
    """Senza l'articolo: «un'oseria» ne ha sei."""
    return len(ELISION.sub("", written))


def unread(doubt: Doubt, written: str) -> Verdict:
    """Decide con il solo vocabolario: il modello manca o il dispositivo è troppo lento."""
    word, weight = doubt.options[0], doubt.weights[0]
    if weight <= 0:
        return Verdict()
    lead = weight - max(doubt.weights[1:], default=float("-inf"))
    if word in doubt.same_sound:
        is_sure = lead >= CLEAR_LEAD
    else:
        is_close = _letters(written) >= LONG_WORD and slip(plain(written), word) <= ONE_LETTER
        is_sure = lead >= CLEAR_LEAD_LETTER and is_close and word not in doubt.compounds
    lowest = max(0.0, weight - CLEAR_LEAD_LETTER)
    close = tuple(option for option, value in zip(doubt.options, doubt.weights, strict=True) if value > lowest)
    return Verdict(close[:MOST_PROPOSED], is_sure)
