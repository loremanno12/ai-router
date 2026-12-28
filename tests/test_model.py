"""Il modello si carica quando serve e si toglie dalla memoria da solo."""
import time
from queue import Queue
from threading import Event

import numpy as np
import pytest

from ai_router.providers.local_model import OnDemandModel


def wait_for(model, state, seconds=5.0):
    limit = time.monotonic() + seconds
    while model.state != state and time.monotonic() < limit:
        time.sleep(0.02)
    return model.state


@pytest.fixture(scope="module")
def model():
    return OnDemandModel(idle_seconds=60)


def test_similar_sentences_have_similar_vectors(model):
    cat, kitten, code = model.encode(
        ["Il gatto dorme sul divano", "Un gattino riposa sul sofà", "Compila il codice sorgente"]
    )
    assert cat.shape == (768,)
    assert np.linalg.norm(cat - kitten) < 0.75 * np.linalg.norm(cat - code)


def test_results_keep_the_order_and_do_not_depend_on_the_company(model):
    texts = ["una frase piuttosto lunga " * n for n in (9, 1, 30, 4, 60, 2)] * 4
    together = model.encode(texts)
    for text, vector in list(zip(texts, together, strict=True))[:6]:
        assert np.linalg.norm(model.encode([text])[0] - vector) < 0.15


def test_counts_tokens(model):
    assert 2 <= model.count_tokens("ciao mondo") <= 4


def test_sleeps_until_needed_and_goes_back_to_sleep():
    model = OnDemandModel(idle_seconds=0.4)
    assert model.state == "asleep"
    before = model.encode(["prova"])
    assert model.state == "ready"
    assert wait_for(model, "asleep") == "asleep"
    assert model.encode(["prova"]) == pytest.approx(before)  # si ricarica da solo
    assert model.state == "ready"


def test_use_keeps_it_awake():
    # Il clock del test avanza solo su richiesta: il carico del PC non simula una pausa utente.
    now = 0.0
    waits = Queue()
    tick = Event()

    def wait_for_clock(seconds):
        waits.put(seconds)
        tick.wait(5)
        tick.clear()

    model = OnDemandModel(idle_seconds=1, clock=lambda: now, sleep=wait_for_clock)
    model.load()
    assert waits.get(timeout=5) == pytest.approx(1)
    for _ in range(4):
        now += 0.75
        model.touch()
        now += 0.25
        tick.set()
        assert waits.get(timeout=5) == pytest.approx(0.75)
        assert model.state == "ready"
    now += 0.75
    tick.set()
    assert wait_for(model, "asleep") == "asleep"


def test_a_missing_file_is_reported_and_retried(tmp_path):
    model = OnDemandModel(folder=tmp_path)
    for _ in range(2):
        with pytest.raises(FileNotFoundError, match=r"model\.onnx"):
            model.encode(["prova"])
        assert model.state == "error"
