"""Scelta del modello: competenze, token, costo, priorità e fornitori."""
import random

import pytest

from ai_router.domain.analysis import load_tasks
from ai_router.domain.models import CatalogModel
from ai_router.domain.ratings import Rating
from ai_router.domain.request import TaskAnalysis
from ai_router.domain.routing_policy import recommend
from ai_router.domain.skills import SkillTable
from ai_router.providers.arena import Boards
from ai_router.providers.artificial_analysis import INDEX_FIELDS, parse_model
from ai_router.providers.demo import MODELS, DemoArena, model_entry

TASKS = load_tasks()
CATALOG = [model for model in (parse_model(model_entry(row)) for row in MODELS) if model]
VOTES = DemoArena().get()
CODE = {"code": 0.6, "instructions": 0.2, "reasoning": 0.2}
STORY = {"creativity": 0.8, "writing": 0.2}


def analysis(difficulty, skills=CODE, answer_tokens=800, input_tokens=50, caution=0.0):
    return TaskAnalysis(
        task="coding",
        variant="write",
        label={"it": "Programmazione", "en": "Coding"},
        skills=skills,
        confidence=0.9,
        uncertain=False,
        vague=False,
        difficulty=difficulty,
        level="medium",
        input_tokens=input_tokens,
        answer_tokens=answer_tokens,
        caution=caution,
    )


def advise(difficulty, priority="balanced", creators=(), models=CATALOG, votes=VOTES, top_n=3, **details):
    return recommend(
        models,
        SkillTable.build(models, votes, TASKS["skills"]),
        analysis(difficulty, **details),
        priority,
        TASKS,
        creators=creators,
        top_n=top_n,
    )


def test_easy_tasks_go_to_a_cheap_model_and_hard_ones_to_a_capable_model():
    easy, hard = advise(0.1).best, advise(0.95).best
    assert easy.model.creator == "Fornitore Epsilon"
    assert hard.ability >= 0.85
    assert easy.cost_usd < hard.cost_usd / 10


@pytest.mark.parametrize("skills", [CODE, STORY])
@pytest.mark.parametrize("difficulty", [0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
def test_priority_moves_cost_and_ability_in_the_expected_direction(difficulty, skills):
    economy, balanced, quality = (
        advise(difficulty, priority, skills=skills).best for priority in ("economy", "balanced", "quality")
    )
    assert economy.cost_usd <= balanced.cost_usd and economy.cost_usd <= quality.cost_usd
    assert economy.ability <= quality.ability and balanced.ability <= quality.ability


def test_each_job_goes_to_its_specialist():
    """Nel catalogo di prova ogni fornitore è più bravo in qualcosa: le scelte devono variare."""
    jobs = [
        CODE,
        STORY,
        {"business": 0.7, "writing": 0.3},
        {"math": 0.8, "reasoning": 0.2},
        {"facts": 0.7, "instructions": 0.3},
    ]
    chosen = {advise(0.5, skills=skills).best.model.family for skills in jobs}
    assert len(chosen) >= 3
    assert advise(0.9, "quality", skills=STORY).best.model.family == "Bussola 3"
    assert advise(0.5, skills={"business": 0.7, "writing": 0.3}).best.model.family == "Cometa 2"
    assert advise(0.5, skills={"math": 0.8, "reasoning": 0.2}).best.model.family == "Delfino Flash"


def test_between_equals_the_better_writer_writes_and_the_better_coder_codes():
    general = [40, 42, 44, 46, 48, 52, 54, 56, 58, 60]
    models = [parse_model(model_entry((f"Modello {value}", "Z", value, value, 1.0, 4.0, 100, 1.0, 5.0))) for value in general]
    pen = parse_model(model_entry(("Penna", "Alfa", 50, 50, 1.0, 4.0, 100, 1.0, 5.0)))
    key = parse_model(model_entry(("Chiave", "Beta", 50, 50, 1.0, 4.0, 100, 1.0, 5.0)))
    strong = {
        "Penna": {"text/writing", "text/creative", "text/instructions", "agent/chat"},
        "Chiave": {"text/coding", "agent/code", "web/overall"},
    }
    ratings = {
        board: {
            model.name: Rating(1200 + 5 * model.indices["intelligence"] + 80 * (board in strong.get(model.name, ())), 5000, "x")
            for model in [*models, pen, key]
        }
        for board in VOTES.ratings
    }
    votes = Boards(ratings, "2026-12-01", 0.0)
    pair = ["Alfa", "Beta"]
    assert advise(0.4, models=[*models, pen, key], votes=votes, creators=pair, skills=STORY).best.model.name == "Penna"
    assert advise(0.4, models=[*models, pen, key], votes=votes, creators=pair, skills=CODE).best.model.name == "Chiave"


def test_caution_asks_for_a_more_capable_model():
    normal, careful = advise(0.3), advise(0.3, caution=0.2)
    assert careful.needed_ability == pytest.approx(normal.needed_ability + 0.2)
    assert careful.best.ability >= normal.best.ability
    assert advise(1.0, "quality", caution=0.9).needed_ability == 0.96


def test_cost_and_tokens_follow_the_model_figures():
    result = advise(0.5, models=CATALOG, creators=["Fornitore Delta"], input_tokens=1000).best
    # Difficoltà 0.5 = ragionamento tipico: (31 - 1.5) s * 210 token/s, a due cifre
    assert result.reasoning_tokens == 6200
    assert result.output_tokens == 6200 + 800
    assert result.cost_usd == pytest.approx((1000 * 0.3 + 7000 * 1.2) / 1_000_000)
    assert result.seconds == pytest.approx(1.5 + 7000 / 210)


def test_harder_tasks_generate_more_reasoning():
    tokens = [advise(d, creators=["Fornitore Delta"]).best.reasoning_tokens for d in (0.1, 0.5, 0.9)]
    assert tokens[0] < tokens[1] < tokens[2]


def test_a_low_price_does_not_win_if_the_model_reasons_too_much():
    """Il prezzo per token inganna: conta quanti token genera il modello."""
    chatty = parse_model(model_entry(("Prolisso", "X", 50, 50, 1.0, 5.0, 200, 1.0, 100.0)))
    concise = parse_model(model_entry(("Conciso", "Y", 50, 50, 2.0, 10.0, 200, 1.0, 3.0)))
    result = advise(0.5, models=[chatty, concise])
    assert chatty.price_output < concise.price_output
    assert result.best.model.name == "Conciso"


def test_ability_is_relative_to_the_whole_catalog_not_to_the_selection():
    result = advise(0.9, creators=["Fornitore Epsilon"])
    assert result.best.ability < 0.6
    assert not result.is_capable


def test_only_selected_providers_are_proposed():
    result = advise(0.5, creators=["Fornitore Alfa", "Fornitore Beta"])
    assert {c.model.creator for c in result.ranking} == {"Fornitore Alfa", "Fornitore Beta"}
    assert advise(0.5, creators=["Inesistente"]) is None


def test_ranking_shows_each_model_once_with_its_best_effort_level():
    result = advise(0.5, top_n=10)
    families = [candidate.model.family for candidate in result.ranking]
    assert len(families) == len(set(families))
    scores = [candidate.score for candidate in result.ranking]
    assert scores == sorted(scores, reverse=True)


def test_most_capable_is_the_reference():
    assert advise(0.1).most_capable.model.name == "Atlante 5 (Max)"
    assert advise(0.1, skills=STORY).most_capable.model.name == "Bussola 3 (High)"


def random_catalog(generator, size):
    models = []
    for number in range(size):
        general = generator.uniform(1, 70)
        first = generator.uniform(0.2, 6)
        models.append(
            CatalogModel(
                id=str(number),
                slug=str(number),
                name=f"Modello {number}",
                creator=f"F{number % 7}",
                indices={name: max(0.0, general + generator.uniform(-6, 10)) for name in INDEX_FIELDS},
                price_input=10 ** generator.uniform(-2, 1.2),
                price_output=generator.choice([0.0, *(10 ** generator.uniform(-1.3, 1.9) for _ in range(9))]),
                tokens_per_second=generator.uniform(5, 400),
                first_token_seconds=first,
                first_answer_seconds=first + 10 ** generator.uniform(-1, 2.3),
            )
        )
    return models


def test_priorities_keep_their_promise_on_any_catalog():
    """Risparmio non costa mai più di Bilanciato, Qualità non è mai meno capace."""
    generator = random.Random(5)
    for _ in range(300):
        models = random_catalog(generator, generator.choice([1, 3, 30, 120]))
        difficulty = generator.random()
        skills = generator.choice([CODE, STORY, {"law": 0.7, "facts": 0.3}])
        table = SkillTable.build(models, VOTES, TASKS["skills"])
        results = [
            recommend(models, table, analysis(difficulty, skills), priority, TASKS)
            for priority in ("economy", "balanced", "quality")
        ]
        for result in results:
            assert not result.capable or result.is_capable
            chosen = result.best
            for candidate in result.considered:
                if candidate.cost_usd <= chosen.cost_usd and candidate.seconds <= chosen.seconds:
                    assert candidate.ability <= chosen.ability
                    if candidate.ability == chosen.ability:
                        assert (candidate.cost_usd, candidate.seconds) == (chosen.cost_usd, chosen.seconds)
        economy, balanced, quality = (result.best for result in results)
        assert economy.cost_usd <= balanced.cost_usd
        assert quality.ability >= balanced.ability
