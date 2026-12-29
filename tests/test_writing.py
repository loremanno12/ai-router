"""Dalla richiesta al prompt scritto dal modello remoto, attraverso l'API usata dalla pagina."""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_api import FakeCatalog, FakeModel

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.core.errors import WriterError
from ai_router.domain.rewriting import Draft
from ai_router.web.api import create_api
from ai_router.web.errors import add_error_handlers

REQUEST = "crea un sitoweb per il mio ristorrante a milano"
DRAFT = Draft(
    "Crea un sito web per il mio ristorante a Milano",
    "Crea il sito web del mio ristorante a Milano, [nome del locale].\n\nPagine:\n- presentazione con le foto della sala\n"
    "- menu con i prezzi e gli allergeni\n- contatti, orari e mappa\n\nPensalo prima per il telefono, con caricamento rapido. "
    "Consegna un solo file HTML con CSS incorporato.",
    "Qwen 3.8 27B",
)


class FakeWriter:
    """Dà sempre la stessa bozza, oppure l'errore scelto dal test."""

    def __init__(self, draft=DRAFT, problem=None):
        self.draft = draft
        self.problem = problem
        self.asked = []
        self.gate = None

    def status(self):
        return {"state": "ready", "service": "Groq", "models": ["Qwen 3.8 27B"], "retry_at": None}

    def write(self, messages, accept):
        self.asked.append(messages)
        if self.gate:
            self.gate.wait(5)
        if self.problem:
            raise self.problem
        return accept(self.draft)


@pytest.fixture()
def make_client():
    def make(writer, token=""):
        advisor = Advisor(Config(api_token=token), model=FakeModel(), catalog=FakeCatalog(), writer=writer)
        app = FastAPI()
        app.include_router(create_api(advisor, token))
        add_error_handlers(app)
        return TestClient(app, raise_server_exceptions=False)

    return make


def improve(client, prompt=REQUEST, **options):
    return client.post("/api/improve", json={"prompt": prompt, **options}).json()


def test_the_page_receives_the_written_prompt(make_client):
    body = improve(make_client(FakeWriter()))
    improvement, writer = body["improvement"], body["writer"]
    assert improvement["prompt"].startswith(DRAFT.prompt) and improvement["changed"] and not improvement["incomplete"]
    assert improvement["prompt"].endswith("chiedimelo prima di iniziare.")
    assert improvement["corrections"] == [
        {"from": "sitoweb", "to": "sito web"}, {"from": "ristorrante", "to": "ristorante"}, {"from": "milano", "to": "Milano"},
    ]
    assert [field["label"] for field in improvement["fields"]] == ["Nome del locale"]
    assert (writer["name"], writer["service"], writer["state"], writer["retry_at"]) == ("Qwen 3.8 27B", "Groq", "ready", None)


def test_details_and_undone_corrections_do_not_write_again(make_client):
    writer = FakeWriter()
    client = make_client(writer)
    improve(client)
    filled = improve(client, details={"nome del locale": "Da Gino"}, keep=["ristorrante"])["improvement"]
    assert "del mio ristorrante a Milano, Da Gino." in filled["prompt"] and "[" not in filled["prompt"]
    assert "ristorrante" not in [item["from"] for item in filled["corrections"]]
    assert filled["fields"][0]["value"] == "Da Gino"
    assert improve(client, f"  {REQUEST}\n")["writer"]["name"] and len(writer.asked) == 1


def test_the_same_request_from_two_pages_is_written_once(make_client):
    writer = FakeWriter()
    writer.gate = threading.Event()
    client = make_client(writer)
    with ThreadPoolExecutor(2) as pool:
        both = [pool.submit(improve, client) for _ in range(2)]
        threading.Timer(0.3, writer.gate.set).start()
        prompts = {future.result()["improvement"]["prompt"] for future in both}
    assert len(prompts) == 1 and len(writer.asked) == 1


def test_when_nobody_can_write_the_program_does_it_and_says_why(make_client):
    writer = FakeWriter(problem=WriterError("rate_limited", "finite", retry_at=1_800_000_000))
    client = make_client(writer)
    body = improve(client)
    assert body["writer"] == {
        "state": "rate_limited", "name": None, "service": "Groq", "models": ["Qwen 3.8 27B"],
        "retry_at": "2027-01-15T08:00:00+00:00",
    }
    assert body["improvement"]["prompt"] == client.post("/api/advise", json={"prompt": REQUEST}).json()["improvement"]["prompt"]
    writer.problem = None
    assert improve(client)["writer"]["name"] == "Qwen 3.8 27B"  # un errore non si ricorda


def test_a_half_emoji_does_not_break_the_writer(make_client):
    """Un testo tagliato al limite di lunghezza può finire a metà di un'emoji."""
    client = make_client(FakeWriter())
    for text in (f"{REQUEST} \ud83d", f"Traduci in inglese: {'Ciao a tutti, ci vediamo domani. ' * 5}\ud83d"):
        response = client.post("/api/improve", content=json.dumps({"prompt": text}), headers={"Content-Type": "application/json"})
        assert response.status_code == 200 and response.json()["improvement"]["prompt"]


def test_a_written_prompt_is_not_written_again(make_client):
    writer = FakeWriter()
    client = make_client(writer)
    own = improve(client)["improvement"]["prompt"]
    edited = own.replace("[nome del locale]", "Da Gino").replace("presentazione con le foto della sala", "storia della famiglia")
    for text in (own, edited):
        for path in ("improve", "advise"):
            improvement = client.post(f"/api/{path}", json={"prompt": text}).json()["improvement"]
            assert improvement["prompt"] == text and not improvement["changed"] and improvement["finished"], path
    assert len(writer.asked) == 1
    assert improve(client)["improvement"]["prompt"] == own  # la richiesta iniziale ritrova la sua bozza
    assert not improve(client)["improvement"]["finished"]


def test_a_prompt_for_a_prompt_and_a_picture_do_not_ask_questions(make_client):
    template = Draft("Crea un prompt per un post", "Scrivi un prompt riutilizzabile per un post, con spazi come [argomento] e [tono].")
    improvement = improve(make_client(FakeWriter(template)), "crea un prompt per un post")["improvement"]
    assert improvement["prompt"] == template.prompt and not improvement["incomplete"]
    picture = Draft("Crea un logo per la mia pizzeria", "Crea un logo per la mia pizzeria [nome], piatto, in due colori.")
    improvement = improve(make_client(FakeWriter(picture)), "crea un logo per la mia pizzeria")["improvement"]
    assert improvement["prompt"] == picture.prompt and improvement["incomplete"]


def test_a_text_without_a_request_stays_here(make_client):
    writer = FakeWriter()
    client = make_client(writer)
    assert improve(client, "def somma(a, b):\n    return a + b")["writer"]["state"] == "not_needed"
    assert improve(client, "Voglio una casa grande e luminosa. " * 120)["writer"]["state"] == "not_needed"
    assert not writer.asked


def test_limits_token_and_status(make_client):
    client = make_client(FakeWriter(), token="segreto")
    assert client.post("/api/improve", json={"prompt": REQUEST}).status_code == 401
    headers = {"X-AI-Router-Token": "segreto"}
    empty = client.post("/api/improve", json={"prompt": " "}, headers=headers)
    assert empty.status_code == 422 and empty.json()["error"]["code"] == "empty_prompt"
    status = client.get("/api/status", headers=headers).json()
    assert status["writer"] == {"state": "ready", "name": None, "service": "Groq", "models": ["Qwen 3.8 27B"], "retry_at": None}
    metrics = client.get("/api/metrics", headers=headers).json()
    assert metrics["written"] == metrics["not_written"] == 0


def test_without_a_key_the_real_writer_stays_silent():
    advisor = Advisor(Config(), model=FakeModel(), catalog=FakeCatalog())
    assert advisor.status()["writer"]["state"] == "off"
    body = advisor.improve(REQUEST)
    assert body["writer"]["state"] == "off" and body["improvement"]["prompt"]
