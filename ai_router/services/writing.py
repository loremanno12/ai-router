"""Il prompt scritto dal modello remoto: si chiede una volta sola e si ricorda.

Annullare una correzione o compilare un dettaglio non fa ripartire la scrittura: si lavora sulla bozza
ricordata. I testi restano soltanto in memoria e spariscono quando il programma si ferma.
"""
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import replace
from threading import Lock
from typing import Any, Callable, Collection, Mapping, NamedTuple, Optional

from ..core.errors import WriterError
from ..domain.certainty import Suggestion
from ..domain.comparison import find_corrections, put_back
from ..domain.deliverables import Wanted
from ..domain.doubts import WORD
from ..domain.grammar import PROMPT
from ..domain.improver import Improvement
from ..domain.lexicon import plain
from ..domain.rewriting import REQUEST_CHARS, Draft, accept, compose, conversation, split_request
from ..domain.spelling import Correction
from .ports import PromptWriter

REMEMBERED = 50
LONG_PROMPT_WORDS = 25
MOSTLY_THE_SAME = 0.7  # quota delle parole di una bozza che resta quando la si ritocca


class _Written(NamedTuple):
    draft: Draft
    request: str
    material: str  # il testo o il codice incollato, da rimettere in fondo identico


class Rewritten(NamedTuple):
    improvement: Improvement
    corrections: tuple[Correction, ...] = ()
    author: Optional[str] = None  # None se il prompt era già finito
    suggestions: tuple[Suggestion, ...] = ()  # solo dal correttore locale


class WritingService:
    """`wanted` dice quale risultato chiede una richiesta: un testo, un'immagine, un altro prompt."""

    def __init__(
        self, writer: PromptWriter, data: Mapping[str, Any], wanted: Callable[[str, str], Optional[Wanted]]
    ) -> None:
        self._writer = writer
        self._data = data
        self._wanted = wanted
        self._lock = Lock()
        self._written: OrderedDict[str, _Written] = OrderedDict()
        self._underway: dict[str, Future[_Written]] = {}

    def status(self) -> dict[str, Any]:
        return self._writer.status()

    def improve(
        self, prompt: str, language: str, details: Mapping[str, str], keep: Collection[str] = ()
    ) -> Rewritten:
        """Il prompt pronto da copiare. `WriterError` se nessun modello può scriverlo adesso."""
        if self.is_own(prompt):
            return Rewritten(Improvement(prompt.strip()))
        draft, request, material = self._write(prompt.strip())
        text, corrections = put_back(
            draft.prompt, find_corrections(request, draft.corrected, draft.prompt, language), keep
        )
        wanted = self._wanted(draft.corrected, language)
        is_template = wanted is not None and wanted.kind.id == PROMPT  # lì gli spazi da completare sono voluti
        can_ask = not is_template and not (wanted and wanted.kind.board)  # chi genera immagini non fa domande
        improvement = compose(text, material, language, details, self._data["missing"] if can_ask else None)
        if is_template:
            improvement = replace(improvement, is_incomplete=False)
        return Rewritten(improvement, corrections, draft.author)

    def is_own(self, text: str) -> bool:
        """È un prompt scritto qui, magari ritoccato: non va riscritto da capo."""
        text = text.strip()
        words = _words(text)
        with self._lock:
            drafts = [written.draft.prompt for request, written in self._written.items() if request != text]
        for prompt in drafts:
            if prompt == text:
                return True
            own = _words(prompt)
            if len(own) >= LONG_PROMPT_WORDS and len(own & words) >= MOSTLY_THE_SAME * len(own):
                return True
        return False

    def _write(self, text: str) -> _Written:
        with self._lock:
            if text in self._written:
                self._written.move_to_end(text)
                return self._written[text]
            waiting = self._underway.get(text)
            if waiting is None:
                promise = self._underway[text] = Future()
        if waiting is not None:  # la stessa richiesta è già partita: una basta per tutti
            return waiting.result()
        try:
            written = self._ask(text)
        except BaseException as error:
            promise.set_exception(error)
            raise
        else:
            self._remember(text, written)
            promise.set_result(written)
            return written
        finally:
            with self._lock:
                del self._underway[text]

    def _ask(self, text: str) -> _Written:
        request, material = split_request(text)
        if not request or len(request) > REQUEST_CHARS:
            raise WriterError("not_needed", "Il testo non contiene una richiesta da riscrivere")
        messages = conversation(self._data, request, material)
        draft = self._writer.write(messages, lambda found: accept(found, request, self._data))
        return _Written(draft, request, material)

    def _remember(self, text: str, written: _Written) -> None:
        with self._lock:
            self._written[text] = written
            while len(self._written) > REMEMBERED:
                self._written.popitem(last=False)


def _words(text: str) -> set[str]:
    return {plain(word) for word in WORD.findall(text)}
