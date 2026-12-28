"""Classifiche di Arena: copia distribuita, aggiornamento settimanale, errori di rete."""
import json

import pytest
import requests

from ai_router.domain.ratings import Rating, best_per_maker, maker_name, win_chance
from ai_router.providers.arena import BOARDS, PAGE_ROWS, SNAPSHOT_FILE, Arena, Boards

SNAPSHOT = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
DAY = 86_400


class Page:
    def __init__(self, body, status=200):
        self.body = body
        self.status_code = status

    def raise_for_status(self):
        if self.status_code != 200:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self.body


def fake_rows(count=130, date="2027-01-05"):
    """Una pagina alla volta, come datasets-server, con le colonne di tutte le tabelle."""

    def get(url, params, timeout):
        rows = [
            {
                "model_name": f"Modello {number}",
                "rating": 1500 - number,
                "index_score": 1500 - number,
                "vote_count": 1000 + number,
                "organization": "openai" if number % 2 else "google",
                "leaderboard_publish_date": date,
            }
            for number in range(count)
        ]
        start = params["offset"]
        page = rows[start:start + params["length"]]
        return Page({"rows": [{"row": row} for row in page], "num_rows_total": count})

    return get


def test_the_snapshot_has_every_board():
    boards = Boards.parse(SNAPSHOT)
    assert set(boards.ratings) == set(BOARDS)
    assert all(len(models) >= 20 for models in boards.ratings.values())
    assert SNAPSHOT["license"] == "CC BY 4.0"


def test_a_board_that_is_too_short_is_refused():
    broken = {**SNAPSHOT, "boards": {**SNAPSHOT["boards"], "text/writing": {"Solo": [1400, 10, "x"]}}}
    with pytest.raises(ValueError):
        Boards.parse(broken)


def test_without_a_copy_the_snapshot_is_used_and_nothing_is_downloaded(tmp_path):
    later = []
    arena = Arena(tmp_path / "arena.json", clock=lambda: SNAPSHOT["fetched_at"] + DAY, run_later=later.append)
    assert arena.get().published == SNAPSHOT["published"]
    assert later == []


def test_after_a_week_the_boards_are_refreshed_in_the_background(tmp_path):
    later, cache = [], tmp_path / "arena.json"
    arena = Arena(
        cache,
        get=fake_rows(),
        clock=lambda: SNAPSHOT["fetched_at"] + 8 * DAY,
        sleep=lambda seconds: None,
        run_later=later.append,
    )
    old = arena.get()
    assert old.published == SNAPSHOT["published"] and len(later) == 1
    arena.get()
    assert len(later) == 1  # uno alla volta
    later[0]()
    fresh = arena.get()
    assert fresh.published == "2027-01-05"
    assert fresh.dates["video/overall"] == "2027-01-05"
    assert len(fresh.ratings["text/writing"]) == 130  # due pagine
    again = Arena(cache, clock=lambda: SNAPSHOT["fetched_at"] + 8 * DAY, run_later=later.append)
    assert again.get().published == "2027-01-05"


def test_a_failed_refresh_keeps_the_old_boards_and_waits(tmp_path):
    later = []

    def offline(url, params, timeout):
        raise requests.ConnectionError("no network")

    arena = Arena(
        tmp_path / "arena.json",
        get=offline,
        clock=lambda: SNAPSHOT["fetched_at"] + 8 * DAY,
        sleep=lambda seconds: None,
        run_later=later.append,
    )
    arena.get()
    later[0]()
    assert arena.get().published == SNAPSHOT["published"]
    assert len(later) == 1  # si riprova solo più tardi
    assert not (tmp_path / "arena.json").exists()


def test_a_short_download_is_not_saved(tmp_path):
    later = []
    arena = Arena(
        tmp_path / "arena.json",
        get=fake_rows(count=5),
        clock=lambda: SNAPSHOT["fetched_at"] + 8 * DAY,
        sleep=lambda seconds: None,
        run_later=later.append,
    )
    arena.get()
    later[0]()
    assert arena.get().published == SNAPSHOT["published"]
    assert not (tmp_path / "arena.json").exists()


def test_a_damaged_copy_falls_back_to_the_snapshot(tmp_path):
    (tmp_path / "arena.json").write_text("{", encoding="utf-8")
    arena = Arena(tmp_path / "arena.json", clock=lambda: SNAPSHOT["fetched_at"], run_later=lambda work: None)
    assert arena.get().published == SNAPSHOT["published"]


def test_refresh_can_be_switched_off(tmp_path):
    later = []
    arena = Arena(tmp_path / "arena.json", refresh_days=0, clock=lambda: 10**10, run_later=later.append)
    arena.get()
    assert later == []


def test_pages_are_asked_with_a_stable_order(tmp_path):
    asked = []
    rows = fake_rows(count=PAGE_ROWS + 1)

    def get(url, params, timeout):
        asked.append(params)
        return rows(url, params, timeout)

    Arena(tmp_path / "arena.json", get=get)._download_board("text_style_control", "overall")
    assert [params["offset"] for params in asked] == [0, PAGE_ROWS]
    assert all(params["orderby"] == '"model_name"' for params in asked)


def test_the_favourite_of_each_maker_with_its_place():
    ratings = {
        "A1": Rating(1400, 100, "openai"),
        "A2": Rating(1390, 100, "openai"),
        "B1": Rating(1380, 100, "google"),
        "C1": Rating(1300, 100, "bfl"),
    }
    ranked = best_per_maker(ratings)
    assert [(name, place) for name, _, place in ranked] == [("A1", 1), ("B1", 3), ("C1", 4)]
    assert [name for name, _, _ in best_per_maker(ratings, ["Google"])] == ["B1"]
    assert not best_per_maker(ratings, ["Nessuno"])
    assert maker_name("bfl") == "Black Forest Labs" and maker_name("meta") == "Meta"


def test_win_chance_follows_the_scores():
    assert win_chance(1500, 1500) == pytest.approx(0.5)
    assert win_chance(1400, 1500) < 0.5 < win_chance(1600, 1500)
