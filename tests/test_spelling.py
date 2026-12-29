"""Refusi: si correggono le parole sbagliate, mai quelle giuste o il senso della richiesta."""
import json
import random
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.domain.doubts import WORD
from ai_router.domain.lexicon import Lexicon, damerau
from ai_router.domain.spelling import Checked, SpellingCorrector
from ai_router.domain.text import ABOUT_SPELLING, PROTECTED, detect_language, tidy
from ai_router.providers.word_judge import WordJudge
from ai_router.web.app import create_app

EXAMPLES = json.loads((Path(__file__).parent / "typos.json").read_text(encoding="utf-8"))
NAMES = [name for row in json.loads((Path(__file__).parent / "names.json").read_text(encoding="utf-8")).values() for name in row.split()]


@pytest.fixture(scope="module")
def lexicon():
    return Lexicon()


@pytest.fixture(scope="module")
def judge():
    return WordJudge(idle_seconds=60)


@pytest.fixture(scope="module")
def corrector(lexicon, judge):
    return SpellingCorrector(lambda: lexicon, judge)


def checked(corrector, text, **choices):
    language = detect_language(text)
    return corrector.correct(tidy(text, language), language, **choices)


def right_choices(result, meant):
    """Chi scrive sceglie, fra le parole proposte, quella che voleva."""
    return {item.word: next((o for o in item.options if o.casefold() in meant.casefold()), item.options[0]) for item in result.suggestions}


def test_most_typos_are_fixed_and_the_others_need_one_click(corrector):
    alone, wrong = 0, []
    for item in EXAMPLES["typos"]:
        written, meant = item["written"], item["meant"].casefold()
        result = checked(corrector, written)
        if result.text.casefold() == meant:
            alone += 1
        elif (text := checked(corrector, written, accept=right_choices(result, meant)).text).casefold() != meant:
            wrong.append(text)
    assert alone >= 0.8 * len(EXAMPLES["typos"])
    assert len(wrong) <= 0.07 * len(EXAMPLES["typos"]), wrong


def test_correct_requests_never_change(corrector):
    for text in EXAMPLES["correct"]:
        assert checked(corrector, text) == Checked(tidy(text, detect_language(text)))


def test_unknown_names_are_never_replaced(corrector):
    """«Proxmox» non è un refuso di «promo»: al massimo si chiede, e di rado."""
    results = {name: corrector.correct(f"vorrei sapere qualcosa su {name}", "it") for name in NAMES}
    replaced = {name: result.text for name, result in results.items() if name not in result.text}
    asked = [name for name, result in results.items() if result.suggestions]
    assert len(replaced) <= 0.01 * len(NAMES), replaced
    assert len(asked) <= 0.2 * len(NAMES), asked


def spoiled(word, generator):
    """Un errore di battitura: una lettera saltata, ripetuta, scambiata con la vicina o con quella accanto sulla tastiera."""
    place = generator.randrange(1, len(word) - 1)
    near = dict(zip("abcdefghilmnopqrstuvz", "snvfrghjoknmpowtdyibx", strict=True))
    return generator.choice([
        word[:place] + word[place + 1:], word[:place] + word[place] + word[place:],
        word[:place] + word[place + 1] + word[place] + word[place + 2:],
        word[:place] + near.get(word[place], word[place]) + word[place + 1:],
    ])


def test_random_typos_rarely_become_another_word(corrector, lexicon):
    generator = random.Random(7)
    sentences = [
        text for text in EXAMPLES["correct"] if detect_language(text) == "it"
        and not ("\n" in text or ABOUT_SPELLING.search(text) or PROTECTED.search(text))
    ]
    alone = proposed = swapped = total = 0
    while total < 120:
        text = tidy(generator.choice(sentences), "it")
        words = [match for match in WORD.finditer(text) if match.group().islower() and len(match.group()) >= 5 and match.group() in lexicon]
        if not words:
            continue
        match = generator.choice(words)
        wrong = spoiled(match.group(), generator)
        if wrong in lexicon:
            continue
        total += 1
        result = corrector.correct(text[:match.start()] + wrong + text[match.end():], "it")
        alone += result.text == text
        proposed += any(match.group() in item.options for item in result.suggestions)
        swapped += result.text != text and wrong not in result.text
    assert alone >= 0.7 * total and alone + proposed >= 0.9 * total and swapped <= 0.02 * total, (alone, proposed, swapped)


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
    assert corrector.correct(text, "it") == Checked(text)


def test_a_doubtful_word_waits_for_the_user(corrector):
    text = "devo scegliere tra un mtuo a tasso fisso o variabile"
    result = corrector.correct(text, "it")
    assert result.text == text and not result.corrections
    assert [item.to_dict() for item in result.suggestions] == [{"from": "mtuo", "to": ["muto", "mutuo"]}]
    chosen = corrector.correct(text, "it", accept={"Mtuo": "mutuo"})
    assert chosen.text == "devo scegliere tra un mutuo a tasso fisso o variabile" and not chosen.suggestions
    assert [item.to_dict() for item in chosen.corrections] == [{"from": "mtuo", "to": "mutuo"}]
    # Solo una delle parole proposte: qui non si può far scrivere altro
    assert corrector.correct(text, "it", accept={"mtuo": "pubblicità"}) == result
    assert corrector.correct(text, "it", keep=["mtuo"], accept={"mtuo": "mutuo"}) == Checked(text)


def test_two_words_written_together_may_be_a_name(corrector):
    """«nonho» è un errore; «stackblitz» unisce due parole piene, e potrebbe essere un nome."""
    assert corrector.correct("scrivi perché nonho pagato la bolletta", "it").text == "scrivi perché non ho pagato la bolletta"
    text = "vorrei sapere qualcosa di più su stackblitz"
    result = corrector.correct(text, "it")
    assert result.text == text and [item.to_dict() for item in result.suggestions] == [{"from": "stackblitz", "to": ["stack blitz"]}]


def test_a_doubtful_word_keeps_its_capitals(corrector):
    [first] = corrector.correct("Piceria a Napoli: scrivi un menu", "it").suggestions
    assert (first.word, first.options) == ("Piceria", ("Pizzeria",))
    shouted = corrector.correct("SCRIVI UN POST PER LA MIA PICERIA", "it")
    assert shouted.text.isupper() and [item.to_dict() for item in shouted.suggestions] == [{"from": "PICERIA", "to": ["PIZZERIA"]}]


def test_without_the_model_only_obvious_typos_are_fixed(lexicon):
    alone = SpellingCorrector(lambda: lexicon)
    text, corrections, suggestions = alone.correct("crea un sito per il mio ristorrante, il mnu e dimmi se e bello", "it")
    assert text == "crea un sito per il mio ristorante, il mnu e dimmi se e bello"
    assert [item.to_dict() for item in corrections] == [{"from": "ristorrante", "to": "ristorante"}]
    assert not suggestions
    assert alone.correct("scrivi una lettra al capo", "it").suggestions[0].options[0] == "lettera"


def test_a_slow_board_does_not_keep_the_user_waiting(lexicon):
    """Finito il tempo, le parole che restano le decide il vocabolario."""
    now = [0.0]
    asked = []

    def slow(questions, language):
        now[0] += 4.0
        asked.extend(questions)
        return [[-30.0, *(-1.0 - 9 * place for place in range(len(question.options) - 1))] for question in questions]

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


def test_a_doubtful_word_reaches_the_page_and_comes_back_chosen():
    config = Config(demo=True)
    body = {"prompt": "toerema di Pitagora"}
    with TestClient(create_app(config, Advisor(config))) as client:
        for path in ("/api/advise", "/api/improve"):
            doubtful = client.post(path, json=body).json()["improvement"]
            assert doubtful["prompt"].startswith("toerema di Pitagora") and not doubtful["corrections"]
            assert doubtful["suggestions"] == [{"from": "toerema", "to": ["teorema"]}]
            chosen = client.post(path, json={**body, "accept": {"toerema": "teorema"}}).json()["improvement"]
            assert chosen["prompt"].startswith("Teorema di Pitagora") and not chosen["suggestions"]
            assert chosen["corrections"] == [{"from": "toerema", "to": "teorema"}]
        for accept in ({"mtuo": "x" * 49}, {"x" * 49: "mutuo"}, {str(number): "x" for number in range(51)}, ["mtuo"]):
            refused = client.post("/api/advise", json={**body, "accept": accept})
            assert refused.status_code == 422 and refused.json()["error"]["message"] == "Valori non validi: accept"


def test_a_doubtful_word_does_not_change_the_advice():
    """Il prompt resta com'è scritto, ma il modello si sceglie come se la parola fosse già corretta."""
    advisor = Advisor(Config(demo=True))
    text = "spiegami se conviene un mtuo a tasso fisso per il mio appartamento"
    doubtful, chosen = advisor.advise(text), advisor.advise(text, accept={"mtuo": "mutuo"})
    assert " mtuo " in doubtful["improvement"]["prompt"] and " mutuo " in chosen["improvement"]["prompt"]
    assert doubtful["analysis"]["task"] == chosen["analysis"]["task"] == "finance"
    assert advisor.advise(text, keep=["mtuo"])["analysis"]["task"] != "finance"  # è un nome: si legge com'è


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
    text, corrections, _ = corrector.correct("VORREI UNA RICIETA PER LA CARBONARA", "it")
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
