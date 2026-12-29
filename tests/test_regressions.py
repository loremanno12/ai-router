"""Casi reali che il programma capiva al contrario, o che lo bloccavano. Ognuno era un difetto."""
import json
import logging
import socket
import time

import pytest
from test_groq import MESSAGES, Reply, Service, written

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.core.errors import WriterError
from ai_router.core.logging import EventFormatter
from ai_router.domain.features import OFFLINE, requested_length
from ai_router.domain.ratings import maker_name
from ai_router.domain.rewriting import WORKS_ON_TEXT, Draft, accept, compose, load_writer, split_request
from ai_router.main import port_is_free

DATA = load_writer()
ONLY_OUTLINE = "Fornisci solo la scaletta"


@pytest.fixture(scope="module")
def demo():
    return Advisor(Config(demo=True))


def quick(call, seconds=1.5):
    started = time.perf_counter()
    call()
    return time.perf_counter() - started < seconds


# --- Il server non si deve bloccare ---


def test_an_open_quote_before_a_long_link_does_not_block_the_server(demo):
    demo.advise("ciao")  # carica i modelli
    assert quick(lambda: demo.advise('Dimmi se vale la pena leggere "https://www.esempio.it/articoli/economia/2026/come-funziona'))


def test_a_row_of_apostrophes_and_many_questions_are_read_at_once():
    assert quick(lambda: WORKS_ON_TEXT.match("'" * 26 + " Titolo"), 0.3)
    questions = Draft("Scrivi un quiz di storia", "Chi vinse? " * 22 + "Scrivi un quiz di storia con queste domande.")
    assert quick(lambda: accept(questions, "scrivi un quiz di storia", DATA), 0.3)


# --- La richiesta non si deve capovolgere ---


@pytest.mark.parametrize("prompt", [
    "Crea un'app per tenere traccia delle spese di casa", "Scrivi un saggio sulla struttura del DNA",
    "Scrivi un articolo sull'indice di massa corporea", "Crea una presentazione sulla struttura della cellula",
])
def test_a_word_of_the_topic_does_not_ask_for_an_outline(demo, prompt):
    assert ONLY_OUTLINE not in demo.advise(prompt)["improvement"]["prompt"]


@pytest.mark.parametrize("prompt", [
    "Prepara la scaletta di un report sulle vendite", "Crea la struttura di una tesi sul turismo", "Mi serve l'indice della tesi",
])
def test_an_outline_is_still_an_outline(demo, prompt):
    assert ONLY_OUTLINE in demo.advise(prompt)["improvement"]["prompt"]


@pytest.mark.parametrize("prompt", [
    "Analizza il contratto da un punto di vista legale", "Scrivi una relazione dettagliata con almeno 3 esempi",
    "Crea una pagina web per il mio ristorante", "Scrivi una domanda di assunzione", "Scrivi una pagina di vendita per il mio corso",
    "Scrivi un saggio con 2 domande finali", "Una storia ambientata in un punto della città",
])
def test_these_numbers_do_not_say_how_long_the_answer_is(prompt):
    assert requested_length(prompt) is None


@pytest.mark.parametrize("prompt, tokens", [
    ("Riassumi in tre punti", 120), ("Scrivi un tema di 3 pagine", 1950), ("Riassumi in una frase", 28), ("max 200 parole", 300),
    ("Fammi una lista di 10 idee regalo", 400), ("Dammi almeno 5 consigli", 200), ("Rispondi con 3 punti", 120),
    ("Write a one-page summary", 650), ("Scrivi una pagina di diario", 650),
])
def test_a_real_length_still_counts(prompt, tokens):
    assert requested_length(prompt) == tokens


def test_a_shop_in_a_field_is_not_a_length(demo):
    answer = demo.advise("Crea un business plan", details={"business": "un punto vendita di scarpe a Milano"})
    assert answer["analysis"]["answer_tokens"] > 1500


@pytest.mark.parametrize("prompt, is_offline", [
    ("un report sulla vita senza internet", False), ("un itinerario con mappe offline", False), ("usa solo dati aggiornati al 2026", False),
    ("rispondi senza cercare sul web", True), ("usa solo i documenti allegati", True), ("senza fonti esterne", True),
    ("basati solo sui documenti.", True),
])
def test_offline_is_a_limit_only_when_it_is_asked(prompt, is_offline):
    assert bool(OFFLINE.search(prompt)) is is_offline


@pytest.mark.parametrize("prompt", ["quanto costa un logo", "come faccio una foto alla luna", "descrivi questa immagine"])
def test_a_question_about_a_picture_wants_an_answer(demo, prompt):
    assert demo.advise(prompt)["media"] is None


def test_a_percentage_is_a_simple_calculation(demo):
    assert demo.advise("quanto fa 15% di 340")["improvement"]["added"] == ""


# --- Frasi e codice ---


@pytest.mark.parametrize("prompt", [
    "scrivi un biglietto di auguri per {nome}", "try to explain quantum physics to a child (keep it simple)",
    "return policy for my online shop: 30 days, no questions asked", "Crea un sito con:\nprenotazioni online;\nmenu con i prezzi;\ngalleria;",
])
def test_a_sentence_is_not_code(prompt):
    assert split_request(prompt) == (prompt, "")


# --- Maiuscole e nomi ---


@pytest.mark.parametrize("prompt", [
    "Una ricetta toscana con i fagioli", "Come aprire un conto in una banca svizzera", "Confronta tre trapani a batteria", "Non lo so come si fa",
])
def test_common_words_keep_their_small_letter(demo, prompt):
    assert demo.advise(prompt.replace("lo so", "lo sò"))["improvement"]["prompt"].splitlines()[0] == prompt


def test_places_and_new_tools_keep_their_name(demo):
    assert "dell'Android" in demo.advise("come tolgo il pin dalla sim dell'android")["improvement"]["prompt"]
    assert "about unity" in demo.advise("write a poem about unity and peace", ui_language="en")["improvement"]["prompt"]
    assert "Toscana e in Svizzera" in demo.advise("un viaggio in toscana e in svizzera")["improvement"]["prompt"]
    assert "Vercel" in demo.advise("crea un'app con vercel")["improvement"]["prompt"]
    assert "Proxmox" in demo.advise("installa proxmox e crea una vm")["improvement"]["prompt"]


def test_a_correction_next_to_a_comma_can_be_undone(demo):
    text = "crea un reporti, breve, sulle api"
    [correction] = demo.advise(text)["improvement"]["corrections"]
    assert correction == {"from": "reporti", "to": "report"}
    assert "reporti, breve" in demo.advise(text, keep=["reporti"])["improvement"]["prompt"]


# --- Ciò che torna dal modello remoto ---


@pytest.mark.parametrize("request_text, prompt", [
    ("Scrivi una mail a clienti e/o fornitori per la chiusura estiva.", "Scrivi una mail per avvisare clienti e fornitori della chiusura estiva."),
    ("Scrivi 1 pagina sulla storia di Roma.", "Scrivi una pagina sulla storia di Roma, per studenti delle medie."),
    ("Scrivi un articolo di 1000 parole sul caffè.", "Scrivi un articolo di 1.000 parole sul caffè, per un blog."),
    ("Riassumi le regole (vedi https://esempio.it/regole).", "Riassumi le regole di https://esempio.it/regole in dieci punti."),
    ("Consiglia un regalo uomo/donna sotto i 50 euro.", "Consiglia un regalo adatto a un uomo o a una donna, sotto i 50 euro."),
])
def test_nothing_was_lost(request_text, prompt):
    assert accept(Draft(request_text, prompt), request_text, DATA).prompt == prompt


def test_a_lost_path_comes_back_whole():
    draft = Draft("Trova l'errore in src/main.py e spiegalo.", "Trova l'errore nel file principale del progetto e spiegalo.")
    assert accept(draft, draft.corrected, DATA).prompt.endswith(": src/main.py")


def test_a_number_inside_another_one_is_lost():
    draft = Draft("Organizza una cena per 5 persone il 25 dicembre.", "Organizza la cena del 25 dicembre, con menu e lista della spesa.")
    assert accept(draft, draft.corrected, DATA).prompt.endswith("5 persone")


def test_the_ninth_blank_is_not_forgotten():
    text = "Scrivi una lettera con " + ", ".join(f"[campo {n}]" for n in "abcdefghij") + "."
    details = {f"campo {n}": n for n in "abcdefgh"}
    assert compose(text, "", "it", details, DATA["missing"]).prompt.endswith(DATA["missing"]["it"])


def test_a_blank_can_have_parentheses():
    fields = compose("Prenota per [data (gg/mm)] da [città di partenza].", "", "it", {}, DATA["missing"]).fields
    assert [field.id for field in fields] == ["data (gg/mm)", "città di partenza"]


def test_a_list_of_numbers_is_not_a_blank():
    fields = compose("Calcola la media dei voti [8, 7, 9, 6] di [nome dello studente].", "", "it", {}, DATA["missing"]).fields
    assert [field.id for field in fields] == ["nome dello studente"]


def test_a_limit_without_a_time_is_not_announced():
    def refuse(draft):
        raise ValueError("domande al posto del prompt")

    limit = Reply(429, headers={"retry-after": "120"})
    with pytest.raises(WriterError) as problem:
        Service(qwen=written("no"), big=limit, small=limit).writer().write(MESSAGES, refuse)
    assert problem.value.code != "rate_limited" or problem.value.retry_at


# --- Il resto ---


def test_the_two_sources_agree_on_the_providers():
    assert maker_name("SpaceXAI") == maker_name("xai") and maker_name("Z.ai") == maker_name("zai")


def test_the_log_says_which_model_wrote_and_how_much():
    record = logging.LogRecord("groq", logging.INFO, "", 1, "Prompt scritto", (), None)
    record.fields = {"model": "qwen/qwen3.8-27b", "seconds": 1.2, "tokens": 900}
    assert json.loads(EventFormatter().format(record))["tokens"] == 900


@pytest.mark.skipif(not socket.has_ipv6, reason="qui non c'è IPv6")
def test_a_free_ipv6_port_is_free():
    assert port_is_free("::1", 7998)
