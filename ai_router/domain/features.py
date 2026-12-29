"""Caratteristiche del testo e pesi appresi. L'ordine è compatibile con i pesi distribuiti."""
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

import numpy as np

from ..core.paths import READER_DIR
from .grammar import LEAD
from .text import looks_like_code

LEARNED_FILE = READER_DIR / "tasks.npz"

# Il modello legge solo i primi 128 pezzi di parola: i prompt lunghi si dividono in
# blocchi, dando più peso a inizio e fine, dove di solito sta la richiesta.
CHUNK_CHARS = 400
MAX_MIDDLE_CHUNKS = 4


# "Sei un avvocato esperto. Rivedi..." descrive chi risponde, non il lavoro da fare
EXPERT_ROLE = re.compile(
    r"(?i)^\W*(?:sei un[oa']?|agisci come|comportati come|you are an?|act as an?)\b"
    r"[^.!?\n:]*\b(?:espert\w+|assistente|professionist\w+|senior|avvocat\w+|medico|ingegnere"
    r"|programmatore|sviluppatore|insegnante|professor\w*|consulente|copywriter|traduttore"
    r"|analista|expert|assistant|professional|lawyer|doctor|engineer|programmer|developer"
    r"|teacher|consultant|translator|analyst)\b[^.!?\n:]*[.!?\n:]\s*(?=(?:\S+\s+){2}\S)"
)

# "Traduci questo testo: ..." chiede una traduzione, di qualunque cosa parli il testo
TEXT_JOB = re.compile(
    r"(?i)^\W*(?:traduci|riassumi|sintetizza|correggi|riscrivi|rielabora|parafrasa|estrai|rispondi a"
    r"|converti|translate|summari[sz]e|proofread|rewrite|rephrase|extract|reply to|convert)\w*\b"
    r"[^:\n]{0,160}[:\n]"
)
CONTENT_CHARS = 40

REQUIREMENT = re.compile(
    r"[,;]|\n\s*(?:[-*•]|\d+[.)])|\b(?:inoltre|deve|devono|con|senza|also|must|should|with|without)\b",
    re.IGNORECASE,
)
BRIEF = re.compile(
    r"(?i)\b(brev[ei]|brevemente|concis[oa]|in sintesi|in poche parole|in una riga|una parola|solo il nome|short|brief"
    r"|briefly|concise(ly)?|in one (word|line|sentence)|just (the|one|a) \w+|one word)\b"
)
DETAILED = re.compile(
    r"(?i)\b(dettagliat\w+|in dettaglio|approfondit\w+|complet[oa]|esaustiv\w+|passo passo|detailed|in[- ]depth"
    r"|comprehensive|thorough\w*|exhaustive\w*|step[- ]by[- ]step|full)\b"
)
SIMPLE = re.compile(
    r"(?i)\b(in termini semplici|parole semplici|in modo semplice|semplicemente|semplice|in simple terms|simple|simply"
    r"|beginners?|principiant\w+|hello world|like i'm)\b"
)

NUMBER_WORDS = {
    "un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5,
    "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10, "quindici": 15, "venti": 20,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20,
}

OFFLINE = re.compile(
    # «La vita senza internet», «mappe offline» e «solo dati aggiornati» sono l'argomento, non un divieto
    r"(?i)\b(?:senza (?:(?:usare|consultare|cercare(?: su| sul| in)?|accesso a|accedere a) (?:il |la |l[’'])?(?:web|rete|internet)"
    r"|(?:la )?ricerca (?:sul |su )?(?:web|online|internet)|fonti (?:esterne|online))"
    r"|non (?:cercare|usare|consultare) (?:su |sul |in |il |la )?(?:web|internet|rete|online)"
    r"|(?:solo|soltanto|esclusivamente) (?:su |sui |sulle |sul )?(?:i |le |il |gli )?(?:fonti|dati|materiale|documenti|testo)"
    r" (?:allegat\w+|fornit\w+|incollat\w+|seguent\w+|qui sotto|in allegato|che (?:ti|vi|seg)\w*)"
    r"|(?:solo|soltanto|esclusivamente) (?:sui|sulle|sul|i|le|il|gli) (?:fonti|dati|materiale|documenti|allegati|testo)(?=\s*(?:[.,;:\n]|\Z))"
    r"|(?:no|without) (?:using |searching )?(?:the )?(?:web|browsing|external sources)|(?:use|using) only (?:the )?(?:provided|attached))\b"
)
OUTLINE = re.compile(
    r"(?i)(?:(?:la|una|un|the|an?)\s+|l[’'])?(?:scaletta|struttura|indice|traccia|sommario|outline)"
    r"(?=\s+(?:per|di|del|dell[aeo]|dei|degli|for|of)\b|\s+(?:d|dell)[’']|\s*(?:[.,:;!?\n]|\Z))"
)
OUTLINE_ONLY = re.compile(
    r"(?i)\b(?:solo|soltanto) (?:l[’']|la |un[ao]? )?(?:scaletta|struttura|indice|traccia)\b"
    r"|\b(?:paper|report|essay|thesis) outline\b"
)


def wants_outline(request: str) -> bool:
    """«Crea la scaletta di un saggio», non «un saggio sulla struttura del DNA» o «tenere traccia delle spese»."""
    return bool(OUTLINE.match(request, LEAD.match(request).end()) or OUTLINE_ONLY.search(request))


POINTS = r"punt[oi]|bullet points?|bullets?|points?|pass[io]|passaggi|steps?"
EXTRAS = r"ide[ae]|ideas?|esemp[io]|examples?|consigli|tips|domand[ae]|questions?"
# Unità di lunghezza richieste nel prompt -> token per unità
LENGTH_UNITS = (
    (r"tokens?", 1.0),
    (r"parol[ae]|words?", 1.5),
    (r"caratter[ei]|characters?", 0.28),
    (r"righ[ae]|lines?", 16.0),
    (r"fras[ei]|sentences?", 28.0),
    (r"paragraf[oi]|paragraphs?", 110.0),
    (r"pagin[ae]|pages?", 650.0),
    (r"slides?|diapositiv[ae]", 100.0),
    (r"esercizi|exercises", 110.0),
    (POINTS, 40.0),
    (EXTRAS, 40.0),
)
_NUMBER = r"(?P<number>\d{1,3}(?:[.,]\d{3})+|\d+|" + "|".join(NUMBER_WORDS) + r")"
_LEAD = (
    r"\b(?P<lead>(?:con|with) (?:almeno|at least)|in|con|di|da|a|max|massimo|almeno|circa|entro|dammi|elenca|scrivi|fai|fammi|genera"
    r"|crea|creami|prepara|proponi|suggerisci|give me|list|write|with|about|around|of|under|up to|at most"
    r"|at least|generate|suggest)\.?\s+(?:(?:al massimo|un massimo di|circa|about)\s+)?"
)
EXPLICIT_LENGTH = tuple(
    (re.compile(_LEAD + _NUMBER + r"[\s-]+(?:" + unit + r")\b", re.IGNORECASE), unit, tokens)
    for unit, tokens in LENGTH_UNITS
)
# «In una pagina» è una misura, «crea una pagina» no
MEASURE_OF_ONE = frozenset(("in", "max", "massimo", "entro", "under", "up to", "at most", "scrivi", "write"))
NOT_A_MEASURE = re.compile(r"(?i)\s+(?:web|html|(?:di )?vendita|instagram|facebook|linkedin)\b")


@dataclass(frozen=True)
class Learned:
    """Quanto conta ogni numero: una colonna per variante, poi una per la difficoltà e una per
    il logaritmo dei token della risposta."""

    labels: tuple[str, ...]
    signs: tuple[str, ...]  # gli indizi con cui è stato addestrato, nello stesso ordine
    weights: np.ndarray
    constants: np.ndarray

    @classmethod
    def load(cls, path: Path = LEARNED_FILE) -> "Learned":
        with np.load(path) as saved:
            return cls(
                tuple(saved["labels"].tolist()),
                tuple(saved["signs"].tolist()),
                saved["weights"],
                saved["constants"],
            )

    def save(self, path: Path = LEARNED_FILE) -> None:
        np.savez_compressed(
            path,
            labels=np.array(self.labels),
            signs=np.array(self.signs),
            weights=self.weights.astype(np.float32),
            constants=self.constants.astype(np.float32),
        )

    def read(self, numbers: np.ndarray) -> tuple[np.ndarray, float, float]:
        """Probabilità di ogni variante, difficoltà da 0 a 1, token della risposta."""
        # einsum e non @: il prodotto di matrici di numpy riserverebbe altri 32 MB
        *scores, difficulty, length = np.einsum("i,ij->j", numbers, self.weights) + self.constants
        powers = np.exp(np.array(scores) - max(scores))
        return powers / powers.sum(), _clamp(float(difficulty)), math.exp(min(length, 12.0))


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return min(high, max(low, value))


def _request_only(prompt: str) -> str:
    """Il prompt senza il ruolo dato all'IA e senza il testo su cui lavorare."""
    request = EXPERT_ROLE.sub("", prompt)
    job = TEXT_JOB.match(request)
    if job:
        content = request[job.end():]
        if len(content) >= CONTENT_CHARS and not any(map(looks_like_code, content.split("\n"))):
            return job[0]
    return request


def _split(text: str) -> list[tuple[str, float]]:
    """Blocchi del testo con il loro peso (la somma dei pesi è 1)."""
    if len(text) <= CHUNK_CHARS:
        return [(text, 1.0)]
    chunks = [text[start:start + CHUNK_CHARS] for start in range(0, len(text), CHUNK_CHARS)]
    first, *middle, last = chunks
    if not middle:
        return [(first, 0.6), (last, 0.4)]
    if len(middle) > MAX_MIDDLE_CHUNKS:
        step = len(middle) / MAX_MIDDLE_CHUNKS
        middle = [middle[int(position * step)] for position in range(MAX_MIDDLE_CHUNKS)]
    return [(first, 0.5), (last, 0.3)] + [(chunk, 0.2 / len(middle)) for chunk in middle]


MEASURES = 9


def _measures(prompt: str, tokens: int) -> list[float]:
    """Misure del prompt intero. L'ordine conta: è quello dell'addestramento."""
    lines = prompt.split("\n")
    size = math.log(tokens)
    return [
        size,
        size**2 / 10,
        math.log(len(lines)),
        math.log1p(len(REQUIREMENT.findall(prompt))),
        "```" in prompt or any(map(looks_like_code, lines)),
        prompt.rstrip().endswith("?"),
        BRIEF.search(prompt) is not None,
        DETAILED.search(prompt) is not None,
        SIMPLE.search(prompt) is not None,
    ]


def round_estimate(value: float) -> int:
    """Due cifre significative: è una stima, non un conteggio."""
    if value < 10:
        return round(value)
    step = 10 ** (len(str(int(value))) - 2)
    return int(round(value / step) * step)


def requested_length(prompt: str) -> Optional[float]:
    """Token chiesti in modo esplicito ('in 3 punti', 'max 200 parole'), se ci sono."""
    for pattern, unit, tokens_per_unit in EXPLICIT_LENGTH:
        for match in pattern.finditer(prompt):
            raw = match.group("number").lower()
            digits = re.sub(r"[.,]", "", raw).lstrip("0")
            count = NUMBER_WORDS.get(raw) or int(digits[:8] or "0")
            if _is_a_measure(unit, count, raw, match.group("lead").lower()) and not NOT_A_MEASURE.match(prompt, match.end()):
                return count * tokens_per_unit
    return None


def _is_a_measure(unit: str, count: int, raw: str, lead: str) -> bool:
    """«Da un punto di vista legale», «una pagina web» e «con 3 esempi» non dicono quanto è lunga la risposta."""
    if unit == EXTRAS and lead.startswith(("con", "with")):
        return False
    if count != 1:
        return True
    return unit not in (POINTS, EXTRAS) and (lead in MEASURE_OF_ONE or raw == "one")  # "a one-page summary"


def _read_signs(tasks: Sequence[Mapping[str, Any]]) -> dict[str, tuple[re.Pattern, ...]]:
    """Gli indizi: gruppi di termini tipici di un lavoro o di una sua variante."""
    groups = {}
    for task in tasks:
        groups[task["id"]] = task["patterns"]
        if "decisive" in task:
            groups[f"{task['id']}!"] = task["decisive"]
        for variant in task["variants"]:
            if variant["patterns"]:
                groups[f"{task['id']}/{variant['id']}"] = variant["patterns"]
    return {name: tuple(map(re.compile, patterns)) for name, patterns in groups.items()}
