"""Pulizia automatica del testo e riconoscimento della lingua."""
import time

import pytest

from ai_router.domain.text import MAX_PROMPT_LENGTH, check_prompt, detect_language, is_shouting, tidy


@pytest.mark.parametrize(
    "prompt, code",
    [("", "empty_prompt"), ("  \n", "empty_prompt"), ("a" * (MAX_PROMPT_LENGTH + 1), "prompt_too_long")],
)
def test_unusable_prompts(prompt, code):
    assert check_prompt(prompt)[0] == code


def test_usable_prompt():
    assert check_prompt("ciao") is None


@pytest.mark.parametrize(
    "written, expected",
    [
        ("xké il cielo e' blu ??", "perché il cielo è blu?"),
        ("Perchè qual'è un pò strano , cmq nn capisco", "Perché qual è un po' strano, comunque non capisco"),
        ("La citta' piu' bella", "La città più bella"),
        ("C'e' un problema", "C'è un problema"),
        ("una mail x chiedere ferie", "una mail per chiedere ferie"),
        ("PERCHE' IL CIELO E' BLU", "PERCHÉ IL CIELO È BLU"),
        ("PerchÃ© il cielo Ã¨ blu", "Perché il cielo è blu"),
        ("troppi    spazi\n\n\n\ne righe", "troppi spazi\n\ne righe"),
        ("  \n  ciao   ", "ciao"),
    ],
)
def test_sure_mistakes_are_fixed(written, expected):
    assert tidy(written) == expected


def test_english_mistakes():
    assert tidy("teh function doesnt work, whats wrong??", "en") == "the function doesn't work, what's wrong?"


@pytest.mark.parametrize(
    "text",
    [
        "Si scrive perchè o perché?",  # parla proprio di quell'errore
        "Correggi questo testo: qual'è il problema",
        'Traduci "perchè no" in inglese',
        "Il titolo è 'un pò di luce'",
        "Vai su https://sito.it/perche?a=1  e leggi",
        "Usa `x  ==  nn` qui",
        "calcola x per y e trova x la cui somma è 3",
        "Addestra una nn per classificare",
        "def f(x):\n    return x  +  1\n\n\n\ndef g():\n    pass",
        "SELECT * FROM perche  WHERE  x=1",
        "un po' di pane",
    ],
)
def test_what_must_not_change(text):
    assert tidy(text) == text


def test_code_blocks_stay_identical_and_the_rest_is_fixed():
    code = "```python\ndef f():\n    x  =  1\n\n\n\n    return x\n```"
    assert tidy(f"Sistema:\n{code}\n\n\n\nxkè  sbaglia") == f"Sistema:\n{code}\n\nperché sbaglia"


def test_half_emoji_disappears_and_whole_emoji_stays():
    assert tidy("ciao \ud83d") == "ciao"
    assert tidy("ciao \U0001f600") == "ciao \U0001f600"


def test_tidying_twice_changes_nothing_more():
    for text in ("xké  e' così ??", "Perchè  no", "a , b"):
        assert tidy(tidy(text)) == tidy(text)


@pytest.mark.parametrize(
    "text, language",
    [
        ("Scrivi una poesia", "it"),
        ("Write a poem", "en"),
        ("Centra un div in CSS", "it"),
        ("Traduci in italiano: the cat is on the table and it is the best of the world", "it"),
        ("Translate 'dove si trova la stazione' into English", "en"),
        ("l'architettura dell'app", "it"),
        ("npm install", "??"),
    ],
)
def test_language_of_the_request(text, language):
    assert detect_language(text, "??") == language


@pytest.mark.parametrize("piece", ["x@", " ", "```\n", "a", "'", "a/", "\n", ","])
def test_strange_long_texts_do_not_block_the_program(piece):
    text = "a" + (piece * MAX_PROMPT_LENGTH)[: MAX_PROMPT_LENGTH - 2] + "b"
    started = time.perf_counter()
    tidy(text, detect_language(text))
    assert time.perf_counter() - started < 1


def test_shouting():
    assert is_shouting("SCRIVI UNA MAIL AL CAPO")
    assert not is_shouting("Usa HTML e CSS") and not is_shouting("NASA")
