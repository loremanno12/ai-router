"""Refusi: si correggono le parole sbagliate, mai quelle giuste o il senso della richiesta."""
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.domain.lexicon import Lexicon, damerau
from ai_router.domain.spelling import SpellingCorrector
from ai_router.domain.text import detect_language, tidy
from ai_router.providers.word_judge import WordJudge
from ai_router.web.app import create_app

EXAMPLES = json.loads((Path(__file__).parent / "typos.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def lexicon():
    return Lexicon()


@pytest.fixture(scope="module")
def judge():
    return WordJudge(idle_seconds=60)


@pytest.fixture(scope="module")
def corrector(lexicon, judge):
    return SpellingCorrector(lambda: lexicon, judge)


def corrected(corrector, text):
    language = detect_language(text)
    return corrector.correct(tidy(text, language), language)[0]


def test_most_typos_are_fixed(corrector):
    results = {item["written"]: corrected(corrector, item["written"]) for item in EXAMPLES["typos"]}
    wrong = [text for item in EXAMPLES["typos"] if (text := results[item["written"]]).casefold() != item["meant"].casefold()]
    assert len(wrong) <= 0.07 * len(EXAMPLES["typos"]), wrong


def test_correct_requests_never_change(corrector):
    changed = [text for text in EXAMPLES["correct"] if corrected(corrector, text) != tidy(text, detect_language(text))]
    assert not changed


@pytest.mark.parametrize(
    "written, meant",
    [
        ("il mio computer e lento", "il mio computer è lento"),
        ("il gatto e il cane dormono", "il gatto e il cane dormono"),
        ("i miei amici anno organizzato una festa", "i miei amici hanno organizzato una festa"),
        ("ogni anno organizzo una cena", "ogni anno organizzo una cena"),
        ("ho bisogno di un idea per un regalo", "ho bisogno di un'idea per un regalo"),
        ("scrivi un articolo per un amico", "scrivi un articolo per un amico"),
        ("cerco un altra casa per un amica", "cerco un'altra casa per un'amica"),
        ("scrivi una storia dell orrore", "scrivi una storia dell'orrore"),
        ("che cosa c e da vedere a Lisbona", "che cosa c'è da vedere a Lisbona"),
        ("la vitamina c e la vitamina d", "la vitamina c e la vitamina d"),
        ("io non o capito che cosa ai detto", "io non ho capito che cosa hai detto"),
        ("che differenza c'è tra anno e ano", "che differenza c'è tra anno e ano"),
    ],
)
def test_the_sentence_decides(corrector, written, meant):
    assert corrector.correct(written, "it")[0] == meant


@pytest.mark.parametrize(
    "text",
    [
        "Crea un report di ricerca sull'energia solare in Italia",
        "Confronta Vercel e Netlify per un progetto Next.js",
        "Come si usa numpy.einsum con due matrici?",
        "Riassumi questo articolo: https://www.example.com/ricerca-2026",
        "Scrivi una mail a Giorgio Brambillasca di Trezzano sul Naviglio",
        "Traduci 'I have been workin here since 2019' in italiano",
        "correggi gli errori in questo testo: ieri sono andto al mare",
        "Crea un sito web\n\nCodice: <h1>Ristorrante</h1>",
        "kuoe elh qs",
    ],
)
def test_names_code_quotes_and_material_stay_the_same(corrector, text):
    assert corrector.correct(text, "it") == (text, ())


def test_without_the_model_only_obvious_typos_are_fixed(lexicon):
    alone = SpellingCorrector(lambda: lexicon)
    text, corrections = alone.correct("crea un sito per il mio ristorrante e dimmi se e bello", "it")
    assert text == "crea un sito per il mio ristorante e dimmi se e bello"
    assert [item.to_dict() for item in corrections] == [{"from": "ristorrante", "to": "ristorante"}]


def test_a_slow_board_does_not_keep_the_user_waiting(lexicon):
    """Finito il tempo, le parole che restano le decide il vocabolario."""
    now = [0.0]
    asked = []

    def slow(questions, language):
        now[0] += 4.0
        asked.extend(questions)
        return [[-30.0, *(-1.0 - place for place in range(len(question.options) - 1))] for question in questions]

    corrector = SpellingCorrector(lambda: lexicon, slow, clock=lambda: now[0])
    text = "scrivi una recenzione del ristorrante vicino alla stazzione e di se e buono"
    result = corrector.correct(text, "it")[0]
    assert result == "scrivi una recensione del ristorante vicino alla stazione e di se e buono"
    assert len(asked) == 2 and now[0] == 8.0


def test_a_wrong_model_can_only_choose_among_similar_words(lexicon):
    """Anche se il modello sbaglia sempre, non aggiunge né toglie parole."""
    seen = []

    def contrary(questions, language):
        seen.extend(questions)
        return [[-50.0, *range(len(question.options) - 1)] for question in questions]

    text = "scrivi una letera al mio capo e chiedi un aumento"
    result = SpellingCorrector(lambda: lexicon, contrary).correct(text, "it")[0]
    for before, after in zip(re.findall(r"\w+", text), re.findall(r"\w+", result), strict=True):
        assert before == after or damerau(before, after) <= 2
    assert all(len(question.options) > 1 for question in seen)


@pytest.mark.parametrize(
    "left, right, distance",
    [("ristorrante", "ristorante", 1), ("mial", "mail", 1), ("casa", "cosa", 1), ("piceria", "pizzeria", 2), ("cane", "gatto", 4), ("", "sì", 2)],
)
def test_distance_counts_a_swap_as_one(left, right, distance):
    assert damerau(left, right) == distance == damerau(right, left)


def test_lexicon_knows_words_and_their_neighbours(lexicon):
    assert "ristorante" in lexicon and "ristorrante" not in lexicon and "" not in lexicon
    assert lexicon.zipf("casa", "it") > lexicon.zipf("cassa", "it") > lexicon.zipf("ristorrante", "it") == 0
    near = {item.word: item.distance for item in lexicon.neighbours("ristorrante", "it", 1, 2.0)}
    assert near == {"ristorante": 1}


def test_corrections_reach_the_page():
    config = Config(demo=True)
    with TestClient(create_app(config, Advisor(config))) as client:
        body = client.post("/api/advise", json={"prompt": "crea un sito web per il mio ristorrante"}).json()
        assert body["improvement"]["prompt"].startswith("Crea un sito web per il mio ristorante")
        assert body["improvement"]["corrections"] == [{"from": "ristorrante", "to": "ristorante"}]
        assert client.get("/api/status").json()["speller"] == "ready"


def test_an_undone_correction_stays_undone():
    """Un nome in minuscolo può sembrare un refuso: l'utente deve poter dire di no."""
    config = Config(demo=True)
    text = "crea un reporti sul ristorrante di famiglia, aperto da un anno con un idea di mio nonno"
    with TestClient(create_app(config, Advisor(config))) as client:
        def advise(*keep):
            improvement = client.post("/api/advise", json={"prompt": text, "keep": keep}).json()["improvement"]
            return improvement["prompt"].split("\n")[0], {item["from"]: item["to"] for item in improvement["corrections"]}

        prompt, corrections = advise()
        assert corrections == {"reporti": "report", "ristorrante": "ristorante", "un": "un'"}
        assert prompt.startswith("Crea un report sul ristorante di famiglia") and prompt.endswith("un'idea di mio nonno")
        prompt, corrections = advise("Ristorrante", "reporti")
        assert corrections == {"un": "un'"} and "reporti sul ristorrante" in prompt
        assert advise("ristorrante", "reporti", "un") == (text[0].upper() + text[1:], {})
        assert client.post("/api/advise", json={"prompt": text, "keep": ["x" * 49]}).status_code == 422


def test_capital_letters_are_corrected_too(corrector):
    text, corrections = corrector.correct("VORREI UNA RICIETA PER LA CARBONARA", "it")
    assert text == "VORREI UNA RICETTA PER LA CARBONARA"
    assert [item.to_dict() for item in corrections] == [{"from": "RICIETA", "to": "RICETTA"}]


def test_a_broken_model_does_not_stop_the_advice():
    class Broken:
        state = "error"

        def load(self):
            raise OSError("file mancante")

        def __call__(self, questions, language):
            raise OSError("file mancante")

    result = Advisor(Config(demo=True), judge=Broken()).advise("riassumi la storia del mio ristorrante e dimmi se e bella")
    assert result["advice"]["ranking"]
    assert result["improvement"]["corrections"] == [{"from": "ristorrante", "to": "ristorante"}]
