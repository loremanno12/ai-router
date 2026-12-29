"""Maiuscole: ci vanno sui nomi, non sulle stesse parole quando vogliono dire altro."""
import json
from pathlib import Path

import pytest

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.domain.capitals import CapitalCorrector, load_capitals
from ai_router.domain.lexicon import Lexicon
from ai_router.providers.word_judge import WordJudge

EXAMPLES = json.loads((Path(__file__).parent / "capitals.json").read_text(encoding="utf-8"))
DATA = load_capitals()


@pytest.fixture(scope="module")
def lexicon():
    return Lexicon()


@pytest.fixture(scope="module")
def corrector(lexicon):
    return CapitalCorrector(DATA, lambda: lexicon, WordJudge(idle_seconds=60))


@pytest.fixture(scope="module")
def alone(lexicon):
    return CapitalCorrector(DATA, lambda: lexicon)


def test_names_get_their_capital_letter(corrector):
    results = [(item["meant"], corrector.correct(item["written"], item["language"])[0]) for item in EXAMPLES["corrected"]]
    wrong = [result for meant, result in results if result != meant]
    assert len(wrong) <= 0.07 * len(results), wrong


def test_correct_sentences_never_change(corrector, alone):
    for item in EXAMPLES["correct"]:
        for chosen in (corrector, alone):
            assert chosen.correct(item["text"], item["language"]) == (item["text"], ())


def test_without_the_model_only_sure_names_change(alone):
    text, corrections = alone.correct("scrivi a chiara che a roma usiamo javascript e html", "it")
    assert text == "Scrivi a chiara che a Roma usiamo JavaScript e HTML"
    assert [item.to_dict() for item in corrections] == [
        {"from": "roma", "to": "Roma"}, {"from": "javascript", "to": "JavaScript"}, {"from": "html", "to": "HTML"},
    ]


@pytest.mark.parametrize(
    "written, meant",
    [
        ("CREA UN SITO WEB PER LA NASA A ROMA", "Crea un sito web per la NASA a Roma"),
        ("Crea Un Sito Per La Mia Azienda Di Torino", "Crea un sito per la mia azienda di Torino"),
        ("Lista di sigle: HTML CSS PHP", "Lista di sigle: HTML CSS PHP"),
        ("prima riga senza punto\nseconda riga. terza frase", "Prima riga senza punto\nseconda riga. Terza frase"),
        ("prepara il menu:\npranzo di natale\n- pasta\n- dolce", "Prepara il menu:\nPranzo di natale\n- pasta\n- dolce"),
    ],
)
def test_lines_and_shouting(alone, written, meant):
    assert alone.correct(written, "it")[0] == meant


def test_who_asks_about_mistakes_wants_to_see_them(alone):
    text = "correggi gli errori di marco nel testo: ieri maria è andata a roma"
    assert alone.correct(text, "it")[0] == "Correggi gli errori di Marco nel testo: ieri maria è andata a roma"
    assert alone.correct("correggi l'errore nel mio codice javascript", "it")[0] == "Correggi l'errore nel mio codice JavaScript"
    assert alone.correct("si scrive italia o Italia?", "it") == ("si scrive italia o Italia?", ())


def test_an_undone_capital_stays_small(alone):
    text, corrections = alone.correct("vendo una fiat a torino", "it", keep=["Fiat"])
    assert text == "Vendo una fiat a Torino" and [item.before for item in corrections] == ["torino"]


def test_only_the_request_changes_not_the_material(alone):
    material = "\n\nieri marco è andato a roma. poi è tornato."
    assert alone.correct(f"riassumi questo testo di marco{material}", "it")[0] == f"Riassumi questo testo di Marco{material}"


def test_every_name_is_in_one_list_only():
    for language in ("it", "en"):
        sure = [
            word.lower() for part, kinds in (("both", ("people", "always")), (language, ("always",)))
            for kind in kinds for row in DATA[part][kind] for word in row.split()
        ] + DATA["newer"].lower().split()
        doubtful = {word.lower() for part in ("both", language) for row in DATA[part]["unsure"] for word in row.split()}
        assert len(sure) == len(set(sure)) and not doubtful & set(sure)


def test_the_prompt_of_the_program_has_the_capitals_too():
    """Anche senza modello remoto: è la riserva quando le richieste sono finite."""
    advisor = Advisor(Config(demo=True, arena_refresh_days=0))
    text = "scrivi una mail a giulia di milno per il sitoweb. usa excel"
    assert advisor.advise(text)["improvement"]["suggestions"] == [{"from": "milno", "to": ["Milano"]}]
    improvement = advisor.advise(text, accept={"milno": "Milano"})["improvement"]
    assert improvement["prompt"].startswith("Scrivi una mail a Giulia di Milano per il sito web. Usa Excel")
    assert {"from": "milno", "to": "Milano"} in improvement["corrections"] and improvement["changed"]
    kept = advisor.advise("scrivi una mail a giulia", keep=["giulia"])["improvement"]
    assert kept["prompt"].startswith("Scrivi una mail a giulia")
