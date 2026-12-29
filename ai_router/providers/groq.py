"""Adapter Groq: un modello linguistico scrive il prompt migliorato.

I modelli si provano in ordine. Chi ha finito le richieste, è stato ritirato o non risponde riposa per
un po' e tocca al successivo; chi dà una risposta inutilizzabile riposa solo per quella richiesta. Mentre
riposano tutti non parte niente. Vale per qualsiasi servizio con la stessa API (chat completions con
risposta in JSON): basta cambiare indirizzo e modelli.
"""
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass
from threading import Lock
from typing import Any, Callable, Mapping, Optional, Sequence

import requests

from ..core.errors import WriterError
from ..domain.rewriting import Draft

logger = logging.getLogger(__name__)

SERVICE_NAME = "Groq"
CONNECT_SECONDS = 3.05
TOTAL_SECONDS = 18.0      # per tutti i modelli insieme: poi basta la versione del programma
ANSWER_TOKENS = 2500      # la richiesta corretta, un prompt lungo e il breve ragionamento di GPT-OSS
LONGEST_REST = 86_400.0

# Secondi di riposo quando il servizio non dice quanto aspettare
REST_AFTER_LIMIT = 60.0
REST_AFTER_FAILURE = 20.0
REST_WHEN_MISSING = 3600.0   # modello ritirato o non concesso a questa chiave
REST_WHEN_REFUSED = 600.0    # chiave sbagliata
REST_WHEN_UNUSABLE = 600.0   # risposta inutilizzabile: premere di nuovo consumerebbe solo altre richieste

# Ogni famiglia ha il suo modo per scrivere subito, senza lunghi ragionamenti
SETTINGS: dict[str, dict[str, Any]] = {
    "qwen": {"reasoning_effort": "none", "temperature": 0.5, "top_p": 0.8},
    "gpt-oss": {"reasoning_effort": "low", "include_reasoning": False, "temperature": 0.5},
}
ANSWER_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "improved_prompt",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "corrected": {"type": "string", "description": "The request word for word, with only its mistakes fixed"},
                "prompt": {"type": "string", "description": "The improved prompt for another AI assistant, never the answer"},
            },
            "required": ["corrected", "prompt"],
            "additionalProperties": False,
        },
    },
}
DURATION = re.compile(r"(?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)s)?(?:([\d.]+)ms)?")
SPECIAL_NAMES = {"gpt": "GPT", "oss": "OSS", "qwen": "Qwen", "glm": "GLM", "deepseek": "DeepSeek", "minimax": "MiniMax"}


@dataclass(frozen=True)
class _Rest:
    until: float
    code: str


class _NotNow(Exception):
    """Questo modello non può scrivere: perché, per quanto, e se vale anche per gli altri."""

    def __init__(self, code: str, detail: str, seconds: float, for_everyone: bool = False) -> None:
        super().__init__(detail)
        self.code = code
        self.seconds = seconds
        self.for_everyone = for_everyone
        self.only_this_request = code == "unusable"


def display_name(model: str) -> str:
    """"openai/gpt-oss-120b" → "GPT-OSS 120B", "qwen/qwen3.8-27b" → "Qwen 3.8 27B"."""
    name = re.sub(r"(?<=[a-z]{3})(?=\d)", " ", model.rsplit("/", 1)[-1].lower())
    words = [
        SPECIAL_NAMES.get(word) or (word.upper() if re.fullmatch(r"[\d.]+[bmk]", word) else word.capitalize())
        for word in re.split(r"[\s_-]+", name)
    ]
    return " ".join(words).replace("GPT OSS", "GPT-OSS")


def read_duration(text: Optional[str]) -> Optional[float]:
    """Secondi da "7.66", "2m59.56s" o "120ms", come li scrivono le intestazioni del servizio."""
    text = (text or "").strip().lower()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    match = DURATION.fullmatch(text)
    if not text or not match:
        return None
    try:
        days, hours, minutes, seconds, thousandths = (float(part or 0) for part in match.groups())
    except ValueError:
        return None
    return 86_400 * days + 3600 * hours + 60 * minutes + seconds + thousandths / 1000


def _error_code(response: requests.Response) -> str:
    """Il codice dell'errore per i log. Mai il messaggio: potrebbe citare la richiesta."""
    try:
        error = response.json()["error"]
        code = error.get("code") or error.get("type")
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""
    return f" {code}" if isinstance(code, str) and re.fullmatch(r"\w{1,60}", code) else ""


class GroqWriter:
    def __init__(
        self,
        api_key: str,
        base_url: str,
        models: Sequence[str],
        timeout: float = 10,
        post: Callable[..., requests.Response] = requests.post,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._api_key = api_key
        self._url = f"{base_url}/chat/completions"
        self._models = tuple(models)
        self._timeout = timeout
        self._post = post
        self._clock = clock
        self._lock = Lock()
        self._rests: dict[tuple[str, str], _Rest] = {}  # modello e impronta della richiesta, vuota se vale per tutte

    def status(self) -> dict[str, Any]:
        """Chi può scrivere adesso, senza toccare la rete."""
        state, retry_at = "off", None
        if self._api_key and self._models:
            problem = self._everyone_rests()
            state, retry_at = ("ready", None) if problem is None else (problem.code, problem.retry_at)
        return {
            "state": state,
            "service": SERVICE_NAME,
            "models": [display_name(model) for model in self._models],
            "retry_at": retry_at,
        }

    def write(self, messages: Sequence[Mapping[str, str]], accept: Callable[[Draft], Draft]) -> Draft:
        """La prima bozza che `accept` giudica buona. `WriterError` se nessun modello può darne una."""
        if not self._api_key or not self._models:
            raise WriterError("off", "Manca GROQ_API_KEY nel file .env")
        request = hashlib.sha256(json.dumps(messages[-1]).encode()).hexdigest()  # il testo non si conserva
        problem = self._everyone_rests(request)
        if problem:
            raise problem
        deadline = self._clock() + TOTAL_SECONDS
        reason = "service_error"
        for model in self._models:
            left = deadline - self._clock()
            if self._rest_of(model, request) or left < 1:
                continue
            try:
                return self._ask(model, messages, accept, min(self._timeout, left))
            except _NotNow as refusal:
                if refusal.code != "rate_limited":  # quello si dice solo se riposano tutti: allora si sa anche fino a quando
                    reason = refusal.code
                logger.warning("%s non ha scritto il prompt: %s", display_name(model), refusal)
                self._let_rest(
                    self._models if refusal.for_everyone else (model,), refusal, request if refusal.only_this_request else ""
                )
                if refusal.for_everyone:
                    break
        raise self._everyone_rests(request) or WriterError(reason, "Nessun modello ha scritto un prompt utilizzabile")

    def _ask(
        self, model: str, messages: Sequence[Mapping[str, str]], accept: Callable[[Draft], Draft], timeout: float
    ) -> Draft:
        started = self._clock()
        settings = next((options for family, options in SETTINGS.items() if family in model.lower()), {})
        try:
            response = self._post(
                self._url,
                json={
                    "model": model, "messages": list(messages), "response_format": ANSWER_FORMAT,
                    "max_completion_tokens": ANSWER_TOKENS, **settings,
                },
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=(CONNECT_SECONDS, timeout),
                allow_redirects=False,  # la chiave non deve seguire un reindirizzamento
            )
        except requests.Timeout as error:
            raise _NotNow("unreachable", "tempo scaduto", REST_AFTER_FAILURE) from error
        except requests.RequestException as error:
            raise _NotNow("unreachable", type(error).__name__, REST_AFTER_FAILURE, for_everyone=True) from error
        if response.status_code != 200:
            raise self._refusal(response)
        try:
            body = response.json()
            choice = body["choices"][0]
            if choice.get("finish_reason") == "length":
                raise ValueError("risposta interrotta")
            answer = json.loads(choice["message"]["content"])
            corrected, prompt = answer["corrected"], answer["prompt"]
            if not isinstance(corrected, str) or not isinstance(prompt, str):
                raise TypeError("campi non testuali")
            draft = accept(Draft(corrected, prompt, display_name(model)))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            raise _NotNow("unusable", f"risposta scartata ({error})", REST_WHEN_UNUSABLE) from error
        usage = body.get("usage") if isinstance(body.get("usage"), Mapping) else {}
        logger.info("Prompt scritto", extra={"fields": {
            "model": model, "seconds": round(self._clock() - started, 2), "tokens": usage.get("total_tokens"),
        }})
        return draft

    @staticmethod
    def _refusal(response: requests.Response) -> _NotNow:
        status, headers = response.status_code, response.headers
        detail = f"HTTP {status}{_error_code(response)}"
        if status == 429:
            wait = read_duration(headers.get("retry-after"))
            return _NotNow("rate_limited", detail, REST_AFTER_LIMIT if wait is None else max(1.0, wait))
        if status == 401:
            return _NotNow("refused", detail, REST_WHEN_REFUSED, for_everyone=True)
        if status in (403, 404, 410):
            return _NotNow("service_error", detail, REST_WHEN_MISSING)
        if status in (400, 413, 422):  # riguarda questa richiesta, non il modello
            return _NotNow("unusable", detail, REST_WHEN_UNUSABLE)
        return _NotNow("service_error", detail, REST_AFTER_FAILURE)

    # --- Riposi ---

    def _rest_of(self, model: str, request: str) -> Optional[_Rest]:
        """Il riposo più lungo del modello, fra quello per tutte le richieste e quello per questa."""
        with self._lock:
            found = [self._rests[key] for key in ((model, ""), (model, request)) if key in self._rests]
        return max((rest for rest in found if rest.until > self._clock()), key=lambda rest: rest.until, default=None)

    def _let_rest(self, models: Sequence[str], refusal: _NotNow, request: str) -> None:
        now = self._clock()
        until = now + min(refusal.seconds, LONGEST_REST)
        with self._lock:
            self._rests = {key: rest for key, rest in self._rests.items() if rest.until > now}
            self._rests.update({(model, request): _Rest(until, refusal.code) for model in models})

    def _everyone_rests(self, request: str = "") -> Optional[WriterError]:
        """L'errore da mostrare mentre nessuno può scrivere, con il primo momento in cui riprovare."""
        rests = [self._rest_of(model, request) for model in self._models]
        if not rests or not all(rests):
            return None
        first = min(rests, key=lambda rest: rest.until)
        # Prima ciò che si può cambiare subito, cioè la richiesta; poi le richieste finite, che tornano da sole
        codes = {rest.code for rest in rests}
        code = next((known for known in ("unusable", "rate_limited") if known in codes), first.code)
        return WriterError(code, "Nessun modello disponibile adesso", first.until)
