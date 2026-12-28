"""Riconoscimento del lavoro, della difficoltà e della lunghezza, con il vero modello."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from ai_router.domain.analysis import TaskAnalyzer, load_tasks
from ai_router.domain.features import Learned, requested_length
from ai_router.providers.local_model import OnDemandModel

CASES = json.loads((Path(__file__).parent / "prompts.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def analyzer():
    return TaskAnalyzer(load_tasks(), OnDemandModel(), Learned.load())


@pytest.mark.parametrize("field, allowed_mistakes", [("task", 0.07), ("level", 0.07), ("variant", 0.06)])
def test_recognises_task_level_and_variant(analyzer, field, allowed_mistakes):
    known = [case for case in CASES if field in case]
    wrong = [c["prompt"] for c in known if getattr(analyzer.analyze(c["prompt"]), field) not in c[field]]
    assert len(wrong) <= len(known) * allowed_mistakes, wrong


@pytest.mark.parametrize("prompt", ["asdf qwerty zxcv", "fallo meglio", "continua", "???", "42"])
def test_unclear_prompts_are_uncertain(analyzer, prompt):
    result = analyzer.analyze(prompt)
    assert result.uncertain and result.vague


@pytest.mark.parametrize("prompt", ["ciao", "ricetta carbonara", "integrale di x^2", "sintomi influenza"])
def test_short_but_clear_prompts_are_certain(analyzer, prompt):
    assert not analyzer.analyze(prompt).uncertain


@pytest.mark.parametrize(
    "prompt, wrong",
    [
        ("Let me know the best pizza dough recipe", "coding"),
        ("Rivedi questo accordo di riservatezza", "creative"),
        ("Riassumi questo testo in tre punti", "creative"),
        ("Qual è la funzione del fegato?", "coding"),
    ],
)
def test_everyday_words_do_not_mislead(analyzer, prompt, wrong):
    assert analyzer.analyze(prompt).task != wrong


@pytest.mark.parametrize(
    "prompt, task",
    [
        ("Sei un avvocato esperto. Rivedi questo contratto di lavoro", "legal"),
        ("You are an expert Python developer. Write a script that renames files", "coding"),
        ("Sei un esperto di marketing: crea un piano social per una gelateria", "business"),
        ("Sei un oste medievale: accoglimi nella tua taverna", "creative"),
    ],
)
def test_the_role_given_to_the_ai_is_not_the_job(analyzer, prompt, task):
    assert analyzer.analyze(prompt).task == task


@pytest.mark.parametrize(
    "prompt, task",
    [
        ("Traduci in inglese: il codice Python del server va in errore da ieri, chiamate l'avvocato", "translation"),
        ("Riassumi questa email: caro cliente, il contratto di affitto scade domani e la fattura va pagata", "summary"),
        ("Translate this text into Italian:\nThe patient has a fever and the doctor suggested ibuprofen.", "translation"),
        ("Correggi questa funzione: def somma(a, b): return a - b  # il risultato della somma è sbagliato", "coding"),
    ],
)
def test_the_content_to_work_on_is_not_the_job(analyzer, prompt, task):
    assert analyzer.analyze(prompt).task == task


def test_capital_letters_do_not_matter(analyzer):
    shouted, written = "SCRIVI UNA FUNZIONE CHE ORDINA UNA LISTA", "scrivi una funzione che ordina una lista"
    assert analyzer.analyze(shouted).task == analyzer.analyze(written).task == "coding"


def test_request_at_the_end_of_a_long_text_is_found(analyzer):
    code = "\n".join(f"def total_{n}(items):\n    return sum(row.price for row in items)" for n in range(100))
    result = analyzer.analyze(f"{code}\nPerché questo codice solleva un'eccezione? Correggilo.")
    assert result.task == "coding"
    assert result.input_tokens > 500


def test_answer_length_follows_the_text_to_translate(analyzer):
    short = analyzer.analyze("Traduci in inglese: buongiorno a tutti")
    long = analyzer.analyze("Traduci in inglese: " + "il treno parte alle otto e arriva a mezzogiorno. " * 60)
    assert short.answer_tokens < 200  # la traduzione e, di solito, due parole di spiegazione
    assert long.answer_tokens >= long.input_tokens


def test_notes_flag_what_a_text_model_cannot_do(analyzer):
    assert "needs_web" in analyzer.analyze("Che tempo fa oggi a Milano?").notes
    assert "needs_image_model" in analyzer.analyze("Genera un'immagine di un gatto astronauta").notes
    assert analyzer.analyze("Spiega la fotosintesi").notes == ()


def test_more_caution_where_a_mistake_is_costly(analyzer):
    assert analyzer.analyze("Il mio capo può licenziarmi mentre sono in malattia?").caution > 0.1
    assert analyzer.analyze("Racconta una barzelletta").caution < 0.02


def test_many_threads_can_analyse_together(analyzer):
    prompts = [case["prompt"] for case in CASES[:24]]
    expected = [analyzer.analyze(prompt) for prompt in prompts]
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(analyzer.analyze, prompts)) == expected


@pytest.mark.parametrize(
    "prompt, tokens",
    [
        ("Riassumi questo testo in tre punti", 120),
        ("Scrivi un saggio di 1.000 parole", 1500),
        ("Write an essay of 500 words", 750),
        ("Dammi 10 idee per un regalo", 400),
        ("Spiegalo in massimo 5 righe", 80),
        ("Calcola la distanza tra due punti", None),
        ("Sei un oste medievale", None),
        ("Fammi un programma per 4 settimane", None),
    ],
)
def test_explicit_length(prompt, tokens):
    assert requested_length(prompt) == tokens
