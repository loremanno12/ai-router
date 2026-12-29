"""Il prompt scritto da un modello linguistico remoto: che cosa gli si manda e che cosa si accetta.

Parte soltanto la richiesta. Del materiale incollato sotto (codice, testi, dati) va solo l'inizio, per
capire di che cosa si tratta: l'originale si riattacca identico. Ciò che torna si controlla: deve
essere un prompt nella stessa lingua, parlare della stessa cosa e non perdere dati.
"""
import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional

from ..core.paths import RESOURCES
from ..core.storage import read_json
from .doubts import WORD
from .improver import SEPARATOR, Improvement
from .lexicon import plain
from .prompt_fields import Field
from .text import COMMON_WORDS, PROTECTED, detect_language, is_code_line

WRITER_FILE = RESOURCES / "writer.json"

REQUEST_CHARS = 2000   # chi scrive di più ha già un prompt completo: riassumerlo farebbe perdere dettagli
EXCERPT_CHARS = 600    # del materiale basta l'inizio
PASTED_CHARS = 80      # sotto questa misura non è materiale: il modello lo ricopia senza errori
LONG_BLOCK = 500       # un paragrafo così lungo, accanto a uno breve, di solito è incollato
SHORT_BLOCK = 400
PROMPT_CHARS = 4500
MOST_BLANKS = 8
FIELD_ID_CHARS = 48    # il limite dell'API per i nomi dei campi

FENCE = "```"
LIST_ITEM = re.compile(r"\s*(?:[-*•–]|\d{1,2}[.)])\s")
MOSTLY_CODE = 0.4
WORKS_ON_TEXT = re.compile(
    r"(?i)\W*(?:\w[\w'’]*[^\w'’]\W*){0,4}?(?:tradu[cr]|riassum|sintetizz|corregg|riscriv|riformul|rived|miglior|semplific|parafras"
    r"|analizz|comment|classific|estra[ie]|translat|summari[sz]|correct|proofread|rewrit|rephras|improv|simplif"
    r"|paraphras|analy[sz]|classif|extract|review|edit)\w*"
)

BOX = re.compile(r"\A```(?:[\w-]*\n)?|```\Z")
PREAMBLE = re.compile(r"(?i)\A\s*(?:certo|ecco|sure|here(?:['’]s| is))\b[^\n]{0,80}:\s*\n+")
LOOKS_LIKE_A_LETTER = re.compile(
    r"(?i)\A\s*(?:(?:oggetto|subject)\s*:|(?:gentil[ei]|egregi[oa]?|spett|car[oaie]|ciao|buongiorno|dear|hi|hello)\b)"
)
# Nel codice ** è una potenza e # un commento: lì non si toglie niente
CODE = r"(?m)(?P<code>(?s:```.*?(?:```|\Z))|`[^`\n]+`)|"
MARKDOWN = (
    (re.compile(CODE + r"^#{1,6}\s+"), ""),
    (re.compile(CODE + r"(?<![\w*)\]])\*\*(?P<bold>\S(?:[^*\n]*\S)?)\*\*(?![\w*])"), r"\g<bold>"),
    (re.compile(CODE + r"^(?P<space>\s*)[*•–]\s+"), r"\g<space>- "),
)
# Uno spazio da completare ha delle parole: «[8, 7, 9]» e «[int(x) for x in righe]» sono dati e codice
BLANK = re.compile(r"(?<![\w\])])\[(?=[^\]]*[^\W\d_]{2})(?![^\]]*\w\()([^\[\]\n]{3,80})\](?!\()")
TO_PASTE = re.compile(r"(?i)(?:incolla|inserisci|paste|insert)\b")
NUMBER = re.compile(r"(?<![\w.,])(\d+(?:[.,:/]\d+)*)(\s?%|\s?[€$£]|\s[^\W\d_]{2,14})?")
FIGURE = re.compile(r"\d+(?:[.,:/]\d+)*")
QUOTES = "\"“«'`"
LIST_NUMBER = re.compile(r"(?m)^\s*\d{1,2}[.)](?=\s)")  # «1. prenotazioni»: è un elenco, non un dato
NAME = re.compile(r"(?<=[^\W\d_][ ,'’])[A-ZÀ-Ý][^\W\d_]{2,}")  # maiuscola in mezzo alla frase
NUMBER_WORDS = {
    language: dict(enumerate(words.split(), 1)) for language, words in {
        "it": "un|uno|una due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici"
              " sedici diciassette diciotto diciannove venti",
        "en": "one|an? two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
              " seventeen eighteen nineteen twenty",
    }.items()
}
SAME_WORDS = 0.6    # quota di parole che la richiesta corretta deve avere in comune con l'originale
SAME_SUBJECT = 0.4  # e di parole importanti che devono restare nel prompt
FEW_WORDS = 3       # con meno parole importanti («fallo meglio») il confronto non dice niente


@dataclass(frozen=True)
class Draft:
    """Ciò che restituisce il modello."""

    corrected: str  # la richiesta parola per parola, senza errori
    prompt: str
    author: str = ""


def load_writer(path: Path = WRITER_FILE) -> dict[str, Any]:
    return read_json(path)


# --- Che cosa parte ---


def split_request(text: str) -> tuple[str, str]:
    """La richiesta e il materiale su cui lavorare. Senza una richiesta la prima parte è vuota."""
    text = text.strip()
    fence = text.find(FENCE)
    if fence >= 0:
        before = text[:fence].strip()
        if before:
            return before, text[fence:]
        end = text.rfind(FENCE) + len(FENCE)
        return text[end:].strip(), text[:end]
    lines = text.split("\n")
    start = _code_start(lines)
    if start is None:
        return _split_pasted(text)
    return "\n".join(lines[:start]).strip(), "\n".join(lines[start:]).strip("\n")


def _code_start(lines: list[str]) -> Optional[int]:
    """La prima riga di codice da cui in poi quasi tutto è codice. Dal fondo, così ogni riga si legge una volta."""
    start, written, code = None, 0, 0
    for number in range(len(lines) - 1, -1, -1):
        line = lines[number]
        looks_like_it = is_code_line(line)
        written += bool(line.strip())
        code += looks_like_it and not LIST_ITEM.match(line)
        if looks_like_it and code > MOSTLY_CODE * written:
            start = number
    return start


def _split_pasted(text: str) -> tuple[str, str]:
    """«Traduci in inglese: …», oppure «Riassumi questo articolo» con l'articolo a capo."""
    line, _, below = text.partition("\n")
    works_on_text = WORKS_ON_TEXT.match(line)
    asked, colon, after = text.partition(":")
    if works_on_text and colon and "\n" not in asked and len(after.strip()) >= PASTED_CHARS and not LIST_ITEM.match(after):
        return asked + colon, after.strip()
    below = below.strip()
    is_introduced = works_on_text or line.rstrip().endswith(":")
    if is_introduced and len(below) >= PASTED_CHARS and not LIST_ITEM.match(below):
        return line.strip(), below
    blocks = re.split(r"\n\s*\n", text)
    if any(len(block) >= LONG_BLOCK and not LIST_ITEM.match(block) for block in blocks):
        if len(blocks[0]) <= SHORT_BLOCK:
            return blocks[0].strip(), text[len(blocks[0]):].strip()
        if len(blocks[-1]) <= SHORT_BLOCK:  # prima il testo e in fondo che cosa farne
            return blocks[-1].strip(), text[:-len(blocks[-1])].strip()
    return text, ""


def conversation(data: Mapping[str, Any], request: str, material: str) -> list[dict[str, str]]:
    """Istruzioni, esempi e richiesta. La parte fissa sta all'inizio: il servizio la può riusare."""
    messages = [{"role": "system", "content": "\n".join(data["instructions"])}]
    for example in data["examples"]:
        answer = {name: example[name] for name in ("corrected", "prompt")}
        messages.append(_question(example["request"], example.get("attached", "")))
        messages.append({"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)})
    return [*messages, _question(request, material)]


def _question(request: str, material: str) -> dict[str, str]:
    content = _wrapped("request", request)
    if material:
        cut = "…" if len(material) > EXCERPT_CHARS else ""
        content += "\n" + _wrapped("attached", material[:EXCERPT_CHARS] + cut)
    return {"role": "user", "content": content}


def _wrapped(tag: str, text: str) -> str:
    return f"<{tag}>\n{text.replace(f'</{tag}>', '')}\n</{tag}>"


# --- Che cosa si accetta ---


def accept(draft: Draft, request: str, data: Mapping[str, Any]) -> Draft:
    """La bozza ripulita. `ValueError` se non è un prompt per ciò che è stato chiesto."""
    language = detect_language(request, "")
    prompt = _plain_text(PREAMBLE.sub("", draft.prompt).strip())
    if not prompt or len(prompt) > PROMPT_CHARS:
        raise ValueError("lunghezza del prompt fuori misura")
    if language and detect_language(prompt, language) != language:
        raise ValueError("lingua diversa dalla richiesta")
    corrected = draft.corrected.strip()
    if _overlap(_starts(request, 3), _starts(corrected, 3)) < SAME_WORDS:
        corrected = request  # non è la stessa frase: nessuna correzione da mostrare
    if LOOKS_LIKE_A_LETTER.match(prompt) and not LOOKS_LIKE_A_LETTER.match(corrected):
        raise ValueError("risposta al posto del prompt")
    if re.fullmatch(r"(?:[^\s.?!:][^.?!:\n]*\?\s*){2,}", prompt):
        raise ValueError("domande al posto del prompt")
    subject = _starts(corrected, 5, language)
    if len(subject) >= FEW_WORDS and _overlap(subject, _starts(prompt, 5)) < SAME_SUBJECT:
        raise ValueError("il prompt parla di altro")
    lost = _lost_details(request, corrected, prompt, language)
    if lost:
        prompt += "\n\n" + data["keep"][language or "it"].format(items=", ".join(lost))
    return replace(draft, corrected=corrected, prompt=prompt)


def _plain_text(prompt: str) -> str:
    """Senza grassetti, titoli e il riquadro in cui a volte arriva. Il codice resta identico."""
    is_boxed = prompt.startswith(FENCE) and prompt.endswith(FENCE) and prompt.count(FENCE) == 2
    if is_boxed or prompt.count(FENCE) == 1:
        prompt = BOX.sub("", prompt).strip()
    for pattern, replacement in MARKDOWN:
        prompt = pattern.sub(lambda match, after=replacement: match["code"] or match.expand(after), prompt)
    return prompt


def _starts(text: str, letters: int, language: str = "") -> set[str]:
    """L'inizio di ogni parola, così «ferie» e «feria» contano uguale. Con la lingua, solo le importanti."""
    common = COMMON_WORDS.get(language, frozenset())
    words = [plain(word) for word in WORD.findall(text)]
    if language:
        words = [word for word in words if len(word) >= 4 and word not in common]
    return {word[:letters] for word in words}


def _overlap(wanted: set[str], found: set[str]) -> float:
    return len(wanted & found) / len(wanted) if wanted else 1.0


def _figure(number: str) -> str:
    """«1.000» e «1000», «9:30» e «9.30», «2,5» e «2.5» sono lo stesso dato."""
    return re.sub(r"[,:]", ".", re.sub(r"[.,](?=\d{3}(?!\d))", "", number))


def _fixed_parts(request: str) -> Iterator[str]:
    """Indirizzi, percorsi, citazioni e codice, senza la punteggiatura che li segue."""
    for match in PROTECTED.finditer(request):
        part, start = match.group(), match.start()
        if part[0] not in QUOTES:
            part = part.rstrip(")]!?:;.,")
        if part.startswith("/"):  # «src/main.py» è un percorso; «e/o», «km/h» e «uomo/donna» no
            while start and request[start - 1].isalnum():
                start -= 1
            part = request[start:match.start()] + part
            if part[0] != "/" and "." not in part and part.count("/") < 2:
                continue
        yield part


def _lost_details(request: str, corrected: str, prompt: str, language: str) -> list[str]:
    """Indirizzi, citazioni, codice, numeri e nomi della richiesta che nel prompt non ci sono più."""
    written = prompt.casefold()
    figures = {_figure(number) for number in FIGURE.findall(prompt)}
    lost = [part for part in _fixed_parts(request) if part.strip("\"'`“”«».,;").casefold() not in written]
    words = NUMBER_WORDS.get(language, {})
    for match in NUMBER.finditer(LIST_NUMBER.sub("", PROTECTED.sub(" ", request))):
        number = match.group(1)
        in_words = words.get(int(number)) if number.isdigit() else None
        if _figure(number) not in figures and not (in_words and re.search(rf"\b(?:{in_words})\b", written)):
            lost.append(match.group().strip())
    lost += [name for name in NAME.findall(PROTECTED.sub(" ", corrected)) if name.casefold() not in written]
    return list(dict.fromkeys(lost))


# --- Che cosa si mostra ---


def compose(
    prompt: str, material: str, language: str, details: Mapping[str, str], missing: Optional[Mapping[str, str]] = None
) -> Improvement:
    """Il testo da copiare: con i dettagli scritti nella pagina e, in fondo, il materiale originale.

    `missing` è la frase che fa chiedere i dati rimasti in bianco; senza, il prompt resta incompleto.
    """
    fields = []
    for blank in list(dict.fromkeys(BLANK.findall(prompt)))[:MOST_BLANKS]:
        value = details.get(blank[:FIELD_ID_CHARS], "").strip()
        if value:
            prompt = prompt.replace(f"[{blank}]", value)
        label = {language: blank[:1].upper() + blank[1:]}
        fields.append(Field(
            blank[:FIELD_ID_CHARS], label, {language: ""}, is_long=bool(TO_PASTE.match(blank)), value=value,
        ))
    is_open = BLANK.search(prompt) is not None
    if is_open and missing:
        prompt += f"\n\n{missing[language]}"
    if material and material not in prompt:  # a volte il modello lo ha già ricopiato, identico
        prompt += f"\n\n{material}" if material.startswith(FENCE) else f"\n\n{SEPARATOR}\n\n{material}"
    return Improvement(prompt, is_incomplete=is_open and not missing, fields=tuple(fields))
