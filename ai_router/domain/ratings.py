"""Voti per categoria e confronto tra fornitori, senza accesso alla rete."""
from dataclasses import dataclass, field
from typing import Collection, Mapping, NamedTuple


class Rating(NamedTuple):
    score: float
    votes: int  # 0 = la classifica non li pubblica
    maker: str


@dataclass(frozen=True, eq=False)
class Ratings:
    """Una copia delle classifiche: per ognuna, i voti di ogni modello."""

    ratings: Mapping[str, Mapping[str, Rating]]
    published: str
    fetched_at: float
    dates: Mapping[str, str] = field(default_factory=dict)


# I nomi che la maiuscola iniziale non basta a sistemare
MAKERS = {
    "openai": "OpenAI", "microsoft-ai": "Microsoft", "bytedance": "ByteDance", "bfl": "Black Forest Labs",
    "xai": "xAI", "spacexai": "xAI", "luma-ai": "Luma AI", "minimax": "MiniMax", "stability": "Stability AI",
    "stability-ai": "Stability AI", "leonardo-ai": "Leonardo AI", "nvidia": "NVIDIA", "zai": "Z.ai", "z.ai": "Z.ai",
    "stepfun": "StepFun", "hidream": "HiDream", "pixverse": "PixVerse", "skyreel": "SkyReels",
}
MEDIA_BOARDS = ("image/", "video/")


def maker_name(maker: str) -> str:
    return MAKERS.get(maker.lower(), maker.replace("-", " ").title())


def media_makers(boards: Mapping[str, Mapping[str, Rating]]) -> dict[str, int]:
    """Chi fa modelli di immagini e video, e quanti. Un modello presente in più classifiche vale uno."""
    models: dict[str, set[str]] = {}
    for board, ratings in boards.items():
        if board.startswith(MEDIA_BOARDS):
            for name, rating in ratings.items():
                models.setdefault(maker_name(rating.maker), set()).add(name)
    return {maker: len(names) for maker, names in models.items() if maker}


def best_per_maker(
    ratings: Mapping[str, Rating], makers: Collection[str] = ()
) -> list[tuple[str, Rating, int]]:
    """Il modello preferito di ogni fornitore, con il posto che ha in tutta la classifica.

    Il posto è quello assoluto, anche quando si filtra per fornitore.
    """
    allowed = {maker_name(maker).lower() for maker in makers}
    ranked = sorted(ratings.items(), key=lambda item: -item[1].score)
    best: dict[str, tuple[str, Rating, int]] = {}
    for place, (name, rating) in enumerate(ranked, 1):
        best.setdefault(maker_name(rating.maker).lower(), (name, rating, place))
    chosen = [item for maker, item in best.items() if maker in allowed]
    return chosen if allowed else list(best.values())
