"""Aggiorna `ai_router/resources/arena.json`, la copia delle classifiche di Arena distribuita con il programma.

    python tools/update_arena.py

Il programma si aggiorna già da solo ogni settimana in `data/`: questo serve solo prima di
pubblicare una versione nuova.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai_router.providers.arena import SNAPSHOT_FILE, Arena, Boards


def main() -> None:
    payload = Arena(cache_path=SNAPSHOT_FILE).download()
    boards = Boards.parse(payload)  # si ferma qui se manca qualcosa
    rows = ",\n".join(
        f"  {json.dumps(name)}: {json.dumps(models, ensure_ascii=False, separators=(',', ':'))}"
        for name, models in payload["boards"].items()
    )
    header = {key: value for key, value in payload.items() if key != "boards"}
    content = json.dumps(header, ensure_ascii=False)[:-1] + ', "boards": {\n' + rows + "\n}}\n"
    SNAPSHOT_FILE.write_text(content, encoding="utf-8", newline="\n")
    models = {model for board in boards.ratings.values() for model in board}
    print(f"{len(boards.ratings)} classifiche del {boards.published}, {len(models)} modelli")


if __name__ == "__main__":
    main()
