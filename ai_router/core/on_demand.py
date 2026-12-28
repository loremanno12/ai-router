"""Un oggetto pesante che resta in memoria solo mentre serve."""
import ctypes
import gc
import logging
import threading
import time
from contextlib import contextmanager
from typing import Callable, Generic, Iterator, Optional, TypeVar

Resource = TypeVar("Resource")

logger = logging.getLogger(__name__)


class OnDemand(Generic[Resource]):
    """Si carica al primo uso e si toglie dopo un po' di inattività. Un solo thread alla volta lo usa."""

    def __init__(
        self,
        open_resource: Callable[[], Resource],
        name: str,
        idle_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.idle_seconds = idle_seconds
        self.state = "asleep"  # poi "loading", "ready" oppure "error"
        self._open = open_resource
        self._name = name
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.RLock()
        self._resource: Optional[Resource] = None
        self._last_used = clock()

    def touch(self) -> None:
        """Rimanda lo scaricamento: qualcuno sta usando il programma."""
        with self._lock:
            self._last_used = self._clock()

    def load(self) -> Resource:
        with self._lock:
            self.touch()
            if self._resource is not None:
                return self._resource
            self.state = "loading"
            started = time.perf_counter()
            try:
                self._resource = self._open()
            except Exception:
                self.state = "error"
                raise
            _give_memory_back()  # quella usata solo per leggere i file
            self.touch()  # il tempo di caricamento non è inattività
            self.state = "ready"
            logger.info("%s in memoria in %.1f s", self._name, time.perf_counter() - started)
            threading.Thread(target=self._unload_when_idle, name=f"{self._name}-idle", daemon=True).start()
            return self._resource

    @contextmanager
    def use(self) -> Iterator[Resource]:
        with self._lock:
            yield self.load()
            self.touch()

    def _unload_when_idle(self) -> None:
        while True:
            self._sleep(max(0.01, self._last_used + self.idle_seconds - self._clock()))
            with self._lock:
                if self._clock() - self._last_used >= self.idle_seconds:
                    self._resource = None
                    self.state = "asleep"
                    break
        gc.collect()
        _give_memory_back()
        logger.info("%s tolto dalla memoria: nessuna richiesta da un po'", self._name)


def _give_memory_back() -> None:
    """Su Linux la memoria liberata resta al programma finché non la restituisce."""
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass  # Windows, macOS e Alpine fanno da soli
