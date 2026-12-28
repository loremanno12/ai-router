"""Modelli di testo, prezzi e prestazioni: indipendenti dalla fonte dei dati."""
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Optional

GENERAL_INDEX = "intelligence"

# Alcuni fornitori non trasmettono il ragionamento: lì il "primo token" arriva già a
# ragionamento finito. Si riconoscono perché primo token e prima risposta coincidono.
HIDDEN_REASONING_GAP = 0.05
# Se il nome dice che il modello ragiona, tutto ciò che supera la normale attesa di rete è
# ragionamento; altrimenti si dà per buona un'attesa più lunga, tipica dei fornitori lenti
REASONING_LEVEL = re.compile(r"(?i)\((?!.*non-reasoning)[^)]*\b(low|medium|high|xhigh|max|persistent|reasoning|thinking)\b")
USUAL_START_SECONDS = 1.0
SLOW_START_SECONDS = 3.5

@dataclass(frozen=True)
class CatalogModel:
    id: str
    slug: str
    name: str
    creator: str
    indices: Mapping[str, float]
    price_input: float
    price_output: float
    tokens_per_second: float
    first_token_seconds: float
    first_answer_seconds: float

    @property
    def family(self) -> str:
        """Nome senza il livello di ragionamento: 'Modello 5 (High)' -> 'Modello 5'."""
        return re.sub(r"\s*\([^)]*\)\s*$", "", self.name) or self.name

    @property
    def latency_seconds(self) -> float:
        """Attesa prima che il modello cominci a scrivere o a ragionare."""
        if self.first_answer_seconds - self.first_token_seconds > HIDDEN_REASONING_GAP:
            return self.first_token_seconds
        reasons = REASONING_LEVEL.search(self.name)
        return min(self.first_token_seconds, USUAL_START_SECONDS if reasons else SLOW_START_SECONDS)

    @property
    def typical_reasoning_tokens(self) -> float:
        """Token di ragionamento per una richiesta tipica, ricavati dai tempi misurati.

        L'API gratuita non pubblica i conteggi: si stimano dal tempo che passa
        prima della risposta moltiplicato per la velocità di generazione.
        """
        thinking = max(0.0, self.first_answer_seconds - self.latency_seconds)
        return thinking * self.tokens_per_second


@dataclass(frozen=True)
class Catalog:
    models: tuple[CatalogModel, ...]
    index_version: Optional[float]
    fetched_at: float
    skipped: int = 0
    stale: bool = False

    @property
    def fetched_at_iso(self) -> str:
        return datetime.fromtimestamp(self.fetched_at, tz=timezone.utc).isoformat(timespec="seconds")

    def creators(self) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        for model in self.models:
            counts[model.creator] = counts.get(model.creator, 0) + 1
        return [{"name": name, "models": counts[name]} for name in sorted(counts, key=str.casefold)]
