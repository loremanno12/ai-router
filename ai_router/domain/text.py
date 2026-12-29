"""Controllo, pulizia automatica e lingua del prompt.

La pulizia decide da sola quanto intervenire: corregge solo errori sicuri (codifica
rovinata, spazi doppi, accenti e abbreviazioni) e non tocca mai codice, indirizzi e testo
tra virgolette. Le parole di chi scrive non cambiano.
"""
import re
from functools import partial
from typing import Optional

import ftfy

MAX_PROMPT_LENGTH = 12_000

# Parti di una frase da lasciare com'erano
PROTECTED = re.compile(
    r"(`[^`]+`"                                                # codice in linea
    r"|https?://\S+|www\.\S+|(?<!\S)[^\s@]+@[^\s@]+\.\w+"  # indirizzi
    r"|[A-Za-z]:\\\S+|\.{0,2}/[\w./-]+"                       # percorsi di file
    r"|\"[^\"]+\"|“[^”]+”|«[^»]+»|(?<!\w)'[^']+'(?!\w))"  # citazioni
)
CODE_LINE = re.compile(
    r"^(?: {2,}|\t)\S"
    r"|[{};]\s*$|^\s*[})\]]"
    r"|^\s*(?:def|class|import|from|function|const|let|var|public|private|static|package|using"
    r"|#include|elif|else|try|except|return|print)\b.*[(){}\[\]:;=<]"
    r"|^\s*(?i:select\s.+\sfrom|insert\s+into|update\s.+\sset|create\s+table)\b"
    r"|=>|==|!=|\+=|&&|\|\||::|\w\(\)|</?[a-zA-Z][^>]*>"
    r"|^\s*(?:\$|>>>)\s"
)
MOSTLY_CODE = 0.4  # oltre questa quota di righe il testo si lascia com'è

# Chi parla di ortografia vuole vedere proprio quegli errori
ABOUT_SPELLING = re.compile(
    r"(?i)\b(si scrive|ortograf\w+|accent[oi]|apostrof\w+|refus[oi]|grammatic\w+|battitura"
    r"|corregg\w+|correzion\w+|spell\w*|typos?|proofread\w*|grammar|misspell\w*)\b"
)

ITALIAN_FIXES = {
    r"(?:x|per)(?:ch|k)(?:e'|è|é|e)": "perché",
    r"(?P<stem>poi|ben|fin|affin|anzi|non|pur|sic|giac|cosic)ch(?:è|e')": r"\g<stem>ché",
    r"qual ?'(?: ?)(?P<verb>è|era)": r"qual \g<verb>",
    r"un p(?:ò|o)(?!')": "un po'",
    r"un'altro": "un altro",
    r"nè": "né",
    r"sè": "sé",
    r"(?P<adverb>qu)ì": r"\g<adverb>i",
    r"(?P<verb2>s|st|f)ò": r"\g<verb2>o",
    r"e'": "è",
    r"(?P<before>c|cos|com|dov)'e'": r"\g<before>'è",
    r"x(?= (?:\w+(?:are|ere|ire|rmi|rci|rlo)|favore)\b)": "per",
    r"pi(?:u'|u)": "più",
    r"pu(?:o'|o)": "può",
    r"cio(?:e'|e)": "cioè",
    r"cos(?:i'|i)": "così",
    r"gi(?:a'|a)": "già",
    r"(?P<noun>citt|qualit|attivit|universit|possibilit|velocit|quantit)a'": r"\g<noun>à",
    r"(?P<future>sar|far|potr|dovr|avr)a'": r"\g<future>à",
    r"(?<!una )(?<!la )nn": "non",
    r"cmq": "comunque",
    r"qlcs": "qualcosa",
    r"qlcn": "qualcuno",
    r"anke": "anche",
    r"ke": "che",
}
ENGLISH_FIXES = {
    r"teh": "the",
    r"wich": "which",
    r"becuase": "because",
    r"recieve": "receive",
    r"seperate": "separate",
    r"definately": "definitely",
    r"acheive": "achieve",
    r"untill": "until",
    r"thier": "their",
    r"alot": "a lot",
    r"(?P<verb>do|does|did|is|are|was|were|could|should|would|has|have)nt": r"\g<verb>n't",
    r"youre": "you're",
    r"thats": "that's",
    r"whats": "what's",
}


def _compile(fixes: dict[str, str]) -> list[tuple[re.Pattern, str]]:
    return [
        (re.compile(rf"(?<![\w'-])(?:{wrong})(?![\w'-])", re.IGNORECASE), right)
        for wrong, right in fixes.items()
    ]


FIXES = {"it": _compile(ITALIAN_FIXES), "en": _compile(ENGLISH_FIXES)}

# Parole frequenti che non esistono nell'altra lingua
COMMON_WORDS = {
    "it": frozenset(
        "il lo gli le un un' uno una di d' l' del dell' dello della dei delle degli al all' allo alla"
        " ai alle dal dall' dalla nel nell' nella nei con su sul sull' sulla tra fra che chi non è e ed"
        " ma se come com' cosa cos' perché quale quali quando quanto dove mi ti ci c' si questo questa"
        " questi queste quest' mio mia miei sono ho hai ha posso puoi può voglio vorrei devo deve ogni"
        " senza anche più solo dimmi fammi dammi scrivi scrivimi crea spiega spiegami traduci traducimi"
        " riassumi calcola correggi trova elenca analizza genera confronta progetta prepara consigliami"
        " aiutami aggiungi adatta cerca configura controlla converti costruisci definisci descrivi"
        " dimensiona dimostra discuti disegna estrai esegui fai fingi implementa immagina interpreta"
        " inventa migliora organizza ottimizza parlami pianifica proponi racconta raccontami realizza"
        " rendi rispondi riscrivi risolvi rivedi scegli simula sintetizza sviluppa suggerisci"
        " trasforma verifica".split()
    ),
    "en": frozenset(
        "the an of to is are was were be been for with at by from that this these those my your it"
        " it' its and or but if what what' which how why when where who can can' could should would"
        " will do does doesn' doesnt did don' dont not isn' have has i' you we they their there some any"
        " all each every many much people about into between than then as on because while after before"
        " get more very cause write create make explain give me please translate summarize fix help show"
        " find tell need want best use using add analyze build calculate check choose compare compute"
        " convert describe design develop draft draw generate implement improve list optimize plan"
        " prepare prove refactor reply review rewrite solve suggest".split()
    ),
}


ENOUGH_WORDS = 4
MOSTLY_CONSONANTS = 0.5
MOSTLY_VOWELS = 0.8


def check_prompt(prompt: str) -> Optional[tuple[str, str]]:
    """Coppia (codice, messaggio) se il prompt non si può usare, altrimenti None."""
    if not prompt.strip():
        return "empty_prompt", "Il prompt è vuoto"
    if len(prompt) > MAX_PROMPT_LENGTH:
        return "prompt_too_long", f"Il prompt supera i {MAX_PROMPT_LENGTH} caratteri"
    return None


def detect_language(text: str, fallback: str = "it") -> str:
    """Italiano o inglese. Conta la richiesta: il testo allegato può essere in un'altra lingua.

    `fallback` vale per testi troppo brevi o troppo tecnici per capirlo.
    """
    unquoted = PROTECTED.sub(" ", text)
    if not re.search(r"[a-z]{2}", unquoted.lower()):
        unquoted = text  # è tutto tra virgolette
    request = re.split(r"[:\n]", unquoted, maxsplit=1)[0]
    for part in (request, unquoted[:200], unquoted):
        words = re.findall(r"[a-zàèéìòù]+'?", part.lower())
        found = {language: sum(w in common for w in words) for language, common in COMMON_WORDS.items()}
        if found["it"] != found["en"]:
            return max(found, key=found.get)
    return _language_from_endings(unquoted) or fallback


def _language_from_endings(text: str) -> Optional[str]:
    """Senza parole comuni resta un indizio: quelle italiane finiscono quasi sempre per vocale."""
    words = re.findall(r"[a-zàèéìòù]{3,}", text.lower())
    if len(words) < ENOUGH_WORDS:
        return None
    share = sum(word[-1] in "aeioàèéìòù" for word in words) / len(words)
    if share <= MOSTLY_CONSONANTS:
        return "en"
    return "it" if share >= MOSTLY_VOWELS else None


def looks_like_code(line: str) -> bool:
    return bool(CODE_LINE.search(line))


STRONG_CODE = re.compile(
    r"[;{]\s*$(?<![^\W\d_]{3};)|\w\(\)|</\w+>|(?<![=!<>])=(?!=)\s*\S|^(?: {4,}|\t)\S|^\s*(?:\$|>>>)\s"
    r"|^\s*(?:(?:def|class|function)\s+\w+\s*[({:]|print\s*\(|return\s+[\[({\"'\d-]|(?:import|from)\s+[\w.]+(?:\s+import\b|\s*;|\s*$))"
    r"|^\s*(?i:select\s.+\sfrom|insert\s+into|update\s.+\sset|create\s+table)\b"
)
PROSE_WORDS = 4


def is_code_line(line: str) -> bool:
    """Come `looks_like_code`, ma una frase che cita una parola o un simbolo del codice resta una frase.

    «Return policy for my shop: 30 days», «un biglietto per {nome}» e «- canone;» non sono codice.
    """
    is_sentence = len(re.findall(r"[^\W\d_]{2,}", line)) >= PROSE_WORDS or bool(re.fullmatch(r"\s*(?:[-*•–]\s+)?[^\W\d_][\w\s'’,]*;", line))
    return looks_like_code(line) and not (is_sentence and not STRONG_CODE.search(line))


def is_shouting(text: str) -> bool:
    """Tutto maiuscolo: il modello lo capisce molto meglio in minuscolo."""
    letters = [character for character in text if character.isalpha()]
    return len(letters) >= 12 and sum(c.isupper() for c in letters) > 0.8 * len(letters)


def tidy(text: str, language: str = "it") -> str:
    """Il testo ripulito quanto basta. Codice e citazioni restano identici."""
    text = re.sub(r"\A(?:[ \t]*\n)+", "", _repair(text)).rstrip()
    if "\n" not in text:
        text = text.lstrip()
    outside_blocks = re.sub(r"```.*?(?:```|\Z)", "", text, flags=re.DOTALL).split("\n")
    written = [line for line in outside_blocks if line.strip()]
    if sum(map(is_code_line, written)) > MOSTLY_CODE * len(written):
        return text

    text = text.strip()
    fixes = [] if ABOUT_SPELLING.search(text) else FIXES[language]
    result: list[str] = []
    in_block = False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            in_block = not in_block
        elif not in_block and not is_code_line(line):
            line = _tidy_line(line, fixes)
            if not line and result and not result[-1]:
                continue  # una riga vuota basta
        result.append(line)
    return "\n".join(result)


def _repair(text: str) -> str:
    """Ripara la codifica ("perchÃ©") e toglie i mezzi caratteri, come un'emoji tagliata."""
    text = text.encode("utf-8", "ignore").decode("utf-8")
    text = ftfy.fix_text(
        text,
        unescape_html=False,
        uncurl_quotes=False,
        fix_latin_ligatures=False,
        fix_character_width=False,
        max_decode_length=MAX_PROMPT_LENGTH + 1,
    )
    return text.replace("\u00a0", " ")


def _tidy_line(line: str, fixes: list[tuple[re.Pattern, str]]) -> str:
    # Con un gruppo nel pattern split() alterna testo libero e parti protette
    pieces = PROTECTED.split(re.sub(r"(?<!\s)\s+([!?]+)$", r"\1", line.rstrip()))
    for index in range(0, len(pieces), 2):
        piece = re.sub(r"(?<=\S)[ \t]{2,}", " ", pieces[index])
        piece = re.sub(r"([!?])\1+(?=\s|$)", r"\1", piece)
        piece = re.sub(r"(?<!\s)\s+,(?=\s|$)", ",", piece)
        for wrong, right in fixes:
            piece = wrong.sub(partial(_keep_capital, right), piece)
        pieces[index] = piece
    return "".join(pieces)


def _keep_capital(right: str, match: re.Match) -> str:
    fixed = match.expand(right)
    if len(match[0]) > 2 and match[0].isupper():
        return fixed.upper()
    return fixed[0].upper() + fixed[1:] if match[0][0].isupper() else fixed
