"""Il prompt migliorato: cosa si aggiunge, cosa no e in che lingua."""
import json
from pathlib import Path

import pytest

from ai_router.domain.analysis import TaskAnalyzer, load_tasks
from ai_router.domain.deliverables import DeliverableReader, load_deliverables
from ai_router.domain.features import Learned
from ai_router.domain.improver import Improver, load_improvements
from ai_router.domain.text import detect_language, tidy
from ai_router.providers.local_model import OnDemandModel

CASES = json.loads((Path(__file__).parent / "prompts.json").read_text(encoding="utf-8"))
TEXTS = load_improvements()


@pytest.fixture(scope="module")
def improve():
    model = OnDemandModel()
    analyzer = TaskAnalyzer(load_tasks(), model, Learned.load())
    data = load_deliverables()
    reader = DeliverableReader(data, is_word=lambda word: model.count_tokens(word) == 1)
    improver = Improver(TEXTS, data)

    def run(prompt, details=None):
        language = detect_language(prompt)
        text = tidy(prompt, language)
        own = improver.own_request(text)
        wanted, corrected = reader.read(own, language)
        analysis = analyzer.analyze(corrected, wanted)
        return improver.improve(text.replace(own, corrected, 1), analysis, language, wanted, details)

    return run


def requirements(improvement):
    return [row for row in improvement.added.splitlines() if row.startswith("- ")]


def test_the_words_of_the_user_stay_at_the_beginning(improve):
    for case in CASES:
        result = improve(case["prompt"])
        own = tidy(case["prompt"], detect_language(case["prompt"]))
        assert result.prompt.casefold().startswith(own.casefold())
        assert result.prompt.endswith(result.added)


def test_harder_work_gets_more_requirements(improve):
    simple = requirements(improve("Scrivi una funzione Python che somma due numeri"))
    hard = requirements(
        improve(
            "Progetta l'architettura di un sistema di pagamento distribuito con tolleranza ai guasti"
            " e 50.000 transazioni al secondo"
        )
    )
    assert 2 <= len(simple) <= 3
    assert len(hard) >= 5 and len(hard) > len(simple)


@pytest.mark.parametrize(
    "prompt, expected, unexpected",
    [
        ("vorrei un piano di allenamento per la palestra", "fitness_level", "level"),
        ("Crea dieci esercizi di matematica sulle frazioni", "level", "fitness_level"),
    ],
)
def test_school_and_gym_ask_for_different_levels(improve, prompt, expected, unexpected):
    fields = {item.id for item in improve(prompt).fields}
    assert expected in fields and unexpected not in fields


@pytest.mark.parametrize("prompt", ["ciao", "Grazie!", "Quanto fa 17 per 23?", "Qual è la capitale dell'Australia?"])
def test_some_prompts_are_fine_as_they_are(improve, prompt):
    assert improve(prompt).added == ""


@pytest.mark.parametrize(
    "prompt, unwanted",
    [
        ("Scrivi un'email al capo di massimo 80 parole", "150 parole"),
        ("Scrivi un'email informale al capo di massimo 80 parole", "120 parole"),
        ("Scrivi una sola email per le ferie", "seconda versione"),
        ("Crea una presentazione di 5 slide", "da 8 a 12"),
        ("Crea un sito web in React", "un solo file HTML"),
        ("Fammi 3 esercizi di matematica", "dieci"),
        ("Spiega la fotosintesi con un esempio", "esempio concreto"),
        ("Scrivi una funzione Python con un esempio d'uso", "esempio d'uso con"),
        ("Dammi 5 idee per il nome di un bar", "dieci alternative"),
    ],
)
def test_nothing_is_asked_twice(improve, prompt, unwanted):
    assert unwanted not in improve(prompt).added


@pytest.mark.parametrize(
    "prompt, placeholder",
    [
        ("Traduci questo testo in inglese", "Testo: ["),
        ("Traduci questo testo", "Lingua di arrivo: ["),
        ("Correggi l'errore nel mio codice", "Messaggio di errore: ["),
        ("Correggi questo codice: c'è un errore nell'ultima riga", "Codice: ["),
        ("Give me the main points of this meeting transcript", "Transcript: ["),
        ("Spiega i valori di questi esami del sangue", "Valori: ["),
        ("Ho un file Excel con le vendite per regione: quali tendenze emergono?", "Dati: ["),
        ("fallo meglio", "Obiettivo: ["),
    ],
)
def test_missing_material_is_asked_for(improve, prompt, placeholder):
    assert placeholder in improve(prompt).added


@pytest.mark.parametrize(
    "prompt",
    [
        "Traduci in inglese: buongiorno a tutti, la riunione è spostata a lunedì",
        "Riassumi questa email: Ciao a tutti, la riunione di lunedì è spostata a martedì alle 15.",
        "Correggi questo codice: print('Hello World'",
        "Traduci 'dove si trova la stazione?' in francese",
        "Riassumi l'articolo 3 della Costituzione",
        "Crea un programma che rinomina le foto in base alla data",
        "Riassumi la storia romana in 10 righe",
    ],
)
def test_material_already_there_is_not_asked_for(improve, prompt):
    assert "[" not in improve(prompt).added


@pytest.mark.parametrize("request_text", ["Crea un logo per la mia pizzeria", "Generate a photo of a mountain at sunset"])
def test_image_style_can_be_added_without_a_placeholder(improve, request_text):
    blank = improve(request_text)
    assert any(field.id == "art_style" for field in blank.fields)
    filled = improve(request_text, {"art_style": "vintage"})
    assert filled.prompt.count("vintage") == 1 and "[" not in filled.added


def test_additions_follow_the_language_of_the_prompt(improve):
    assert "Act as" in improve("Write a cover letter for a design job").added
    assert "Agisci come" in improve("Scrivi una lettera di presentazione").added


def test_improving_twice_adds_nothing_more(improve):
    for case in CASES[:80]:
        first = improve(case["prompt"])
        second = improve(first.prompt)
        assert second.prompt == first.prompt
        assert second.added == ""


def test_says_when_something_is_still_to_fill_in(improve):
    first = improve("Traduci questo testo in inglese")
    assert first.is_incomplete and improve(first.prompt).is_incomplete
    filled = first.prompt.replace("[incolla qui il testo, oppure allega il file]", "buongiorno a tutti")
    assert not improve(filled).is_incomplete
    assert not improve("Ordina questa lista [30, 10, 20] in Python").is_incomplete


def test_the_requirements_of_the_user_are_respected(improve):
    prompt = "Scrivi una funzione che ordina una lista\n\nRequisiti:\n- solo libreria standard"
    assert improve(prompt).added == ""


def test_additions_are_separated_from_a_long_text(improve):
    result = improve("Riassumi questo testo:\n" + "Il treno parte alle otto e arriva a mezzogiorno. " * 20)
    assert result.added.startswith("---\n\nRequisiti:")


def test_the_first_letter_becomes_a_capital_only_in_a_sentence(improve):
    assert improve("scrivi una poesia sul mare").prompt.startswith("Scrivi")
    assert improve("npm install non funziona sul mio computer").prompt.startswith("npm")


def test_every_text_exists_in_both_languages():
    variants = {f"{t['id']}/{v['id']}" for t in load_tasks()["tasks"] for v in t["variants"]}
    assert set(TEXTS["lines"]) - {"general"} <= variants
    lines = [line for group in TEXTS["lines"].values() for line in group]
    for line in [*lines, *TEXTS["materials"], *TEXTS["unclear"], TEXTS["title"], TEXTS["error_message"]]:
        assert line["it"].strip() and line["en"].strip()
