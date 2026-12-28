"""Voti per competenza: nomi delle due fonti, livelli non votati, pochi voti, punti di forza."""
import numpy as np
import pytest

from ai_router.domain.analysis import load_tasks
from ai_router.domain.ratings import Rating
from ai_router.domain.skills import SkillTable, read_name
from ai_router.providers.arena import BOARDS, Boards
from ai_router.providers.artificial_analysis import parse_model
from ai_router.providers.demo import MODELS, DemoArena, model_entry

SKILLS = load_tasks()["skills"]
CATALOG = [model for model in (parse_model(model_entry(row)) for row in MODELS) if model]


def model(name, general):
    return parse_model(model_entry((name, "F", general, general, 1.0, 2.0, 100, 1.0, 2.0)))


def boards(scores, votes=5000):
    """La stessa classifica in tutte le categorie; `scores` può cambiare per categoria."""
    ratings = {}
    for board in BOARDS:
        row = scores(board) if callable(scores) else scores
        ratings[board] = {name: Rating(value, votes(name, board) if callable(votes) else votes, "x") for name, value in row.items()}
    return Boards(ratings, "2026-12-01", 0.0)


FIELD = [model(f"Altro {value}", value) for value in (30, 34, 38, 42, 46, 50, 54, 58)]
FIELD_SCORES = {item.name: 1200 + 5 * item.indices["intelligence"] for item in FIELD}


def column(table, skill):
    return table.marks[:, table.names.index(skill)]


@pytest.mark.parametrize(
    "first, second",
    [
        ("Claude Opus 5.6 (High)", "claude-opus-5.6 (high)"),
        ("DeepSeek V4.1 Flash 1214 (Max)", "deepseek-v4.1-flash-20261214 (max)"),
        ("Tencent Hy4", "hy4"),
        ("Gemini 4 Carbon Preview (Low)", "gemini-4-carbon (low)"),
    ],
)
def test_the_same_model_has_the_same_name_in_both_sources(first, second):
    assert read_name(first) == read_name(second)


def test_reasoning_levels_are_read_from_the_name():
    assert read_name("GPT-6.1 Terra (Non-reasoning)")[1] == "none"
    assert read_name("Modello 2 (Xhigh)")[1] == "xhigh"
    assert read_name("Modello 2")[1] == ""


def test_a_level_without_votes_takes_those_of_its_sibling_minus_the_distance():
    high, low = model("Penna 2 (High)", 60), model("Penna 2 (Low)", 44)
    table = SkillTable.build([*FIELD, high, low], boards({**FIELD_SCORES, "Penna 2 (High)": 1600}), SKILLS)
    writing = column(table, "writing")
    assert writing[-1] < writing[-2]
    assert writing[-1] > writing[FIELD.index(next(item for item in FIELD if item.name == "Altro 42"))]


def test_few_votes_count_less_than_many():
    sure, unsure = model("Sicuro", 50), model("Incerto", 50)
    scores = {**FIELD_SCORES, "Sicuro": 1450, "Incerto": 1450}

    def per_board(board):
        # Bravissimi a scrivere, nella media per tutto il resto
        return {**scores, "Sicuro": 1450 if board == "text/writing" else 1450 - 200, "Incerto": 1450 if board == "text/writing" else 1450 - 200}

    def votes(name, board):
        return 20 if name == "Incerto" else 20_000

    table = SkillTable.build([*FIELD, sure, unsure], boards(per_board, votes), SKILLS)
    writing = column(table, "writing")
    assert writing[-1] < writing[-2]


def test_a_model_nobody_voted_still_gets_a_mark():
    weak, strong = model("Nuovo 1", 40), model("Nuovo 2", 60)
    table = SkillTable.build([*FIELD, weak, strong], boards(FIELD_SCORES), SKILLS)
    assert np.isfinite(table.marks).all()
    assert column(table, "writing")[-1] > column(table, "writing")[-2]


def test_strengths_are_where_a_model_does_better_than_its_usual():
    table = SkillTable.build(CATALOG, DemoArena().get(), SKILLS)
    by_name = dict(zip((item.name for item in CATALOG), table.strengths, strict=True))
    assert {"writing", "creativity"} <= set(by_name["Bussola 3 (High)"])
    assert "math" in by_name["Delfino Flash (Max)"]
    assert "writing" not in by_name["Delfino Flash (Max)"]
    talent = table.talent({"writing": 1.0})
    names = [item.name for item in CATALOG]
    assert talent[names.index("Bussola 3 (High)")] > talent[names.index("Delfino Flash (Max)")]


def test_ability_is_one_for_the_best_and_follows_the_weights():
    table = SkillTable.build(CATALOG, DemoArena().get(), SKILLS)
    for weights in ({"writing": 1.0}, {"code": 0.5, "math": 0.5}):
        ability = table.ability(weights)
        assert ability.max() == pytest.approx(1.0)
        assert (ability > 0).all()


def test_every_source_named_in_tasks_exists():
    sources = {source for skill in SKILLS.values() for source in skill["sources"]}
    from ai_router.providers.artificial_analysis import INDEX_FIELDS

    for source in sources:
        kind, name = source.split("/")
        assert name in INDEX_FIELDS if kind == "index" else source in BOARDS


def test_empty_skill_weights_and_zero_indices_give_finite_scores():
    zero = model("Appena arrivato", 0.0)
    table = SkillTable.build([zero], boards({}), SKILLS)
    assert np.isfinite(table.marks).all()
    assert table.ability({}).tolist() == [1.0]
    assert np.isfinite(table.talent({})).all()
