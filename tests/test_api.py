"""API HTTP usate dalla pagina."""
import asyncio
import inspect
import time

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.core.errors import CatalogError
from ai_router.domain.features import MEASURES, Learned
from ai_router.providers.artificial_analysis import build_catalog
from ai_router.providers.demo import MODELS, model_entry
from ai_router.web.api import create_api
from ai_router.web.errors import add_error_handlers

VECTOR = Learned.load().weights.shape[0] - len(Learned.load().signs) - MEASURES


class FakeModel:
    """Vettori tutti uguali: basta per provare il percorso, il riconoscimento ha i suoi test."""

    state = "asleep"

    def touch(self):
        pass

    def load(self):
        self.state = "ready"

    def encode(self, texts):
        self.load()
        return np.zeros((len(texts), VECTOR), dtype=np.float32)

    def count_tokens(self, text):
        return len(text.split())


class FakeCatalog:
    def __init__(self, error=None):
        self.error = error
        self.catalog = build_catalog({"data": [model_entry(row) for row in MODELS], "fetched_at": 1.0})

    def get(self):
        if self.error:
            raise self.error
        return self.catalog

    def status(self):
        return {"available": self.error is None, "error_code": self.error and self.error.code}


@pytest.fixture()
def make_client():
    def make(token="", error=None, demo=False, model=None):
        config = Config(api_token=token, demo=demo, arena_refresh_days=0)
        advisor = Advisor(config, model=model or FakeModel(), catalog=None if demo else FakeCatalog(error))
        app = FastAPI()
        app.include_router(create_api(advisor, config.api_token))
        add_error_handlers(app)
        return TestClient(app, raise_server_exceptions=False)

    return make


def advise(client, prompt, **options):
    return client.post("/api/advise", json={"prompt": prompt, **options})


def test_answer_has_what_the_page_shows(make_client):
    body = advise(make_client(), "Scrivi una funzione Python").json()
    assert body["error"] is None
    assert body["analysis"]["label"]["it"] and body["analysis"]["vague"] is False
    assert body["improvement"]["prompt"].endswith(body["improvement"]["added"])
    assert body["improvement"]["changed"] is True
    ranking = body["advice"]["ranking"]
    assert len(ranking) == 5
    assert {"ability", "strengths", "tokens", "cost_usd", "seconds", "creator"} <= set(ranking[0])
    assert body["advice"]["source"]["votes"]["url"] == "https://arena.ai/leaderboard"
    assert body["analysis"]["skills"] and isinstance(body["improvement"]["fields"], list)
    assert ranking[0]["tokens"]["output"] == ranking[0]["tokens"]["reasoning"] + ranking[0]["tokens"]["answer"]
    assert body["advice"]["source"]["url"] == "https://artificialanalysis.ai/"


def test_estimates_count_the_prompt_that_will_be_sent(make_client):
    body = advise(make_client(), "Scrivi una funzione Python").json()
    words = len(body["improvement"]["prompt"].split())
    assert body["analysis"]["input_tokens"] >= words
    assert body["advice"]["ranking"][0]["tokens"]["input"] == body["analysis"]["input_tokens"]


def test_priority_and_providers_are_respected(make_client):
    client = make_client()
    body = advise(client, "Scrivi codice Python", creators=["Fornitore Alfa"], priority="quality").json()
    assert {item["creator"] for item in body["advice"]["ranking"]} == {"Fornitore Alfa"}
    body = advise(client, "Scrivi codice Python", creators=["Nessuno"]).json()
    assert body["advice"] is None and body["error"]["code"] == "no_models_for_creators"


def test_without_a_key_the_prompt_is_improved_anyway(make_client):
    client = make_client(error=CatalogError("missing_api_key", "manca"))
    response = advise(client, "Scrivi codice Python")
    body = response.json()
    assert response.status_code == 200
    assert body["advice"] is None and body["error"]["code"] == "missing_api_key"
    assert "Requisiti:" in body["improvement"]["prompt"]
    for path in ("/api/creators", "/api/models"):
        response = client.get(path)
        assert response.status_code == 503 and response.json()["error"]["code"] == "missing_api_key"


def test_the_map_has_every_model(make_client):
    client = make_client()
    overview = client.get("/api/models").json()
    assert len(overview["models"]) == overview["source"]["models"] == len(MODELS) - 2
    assert set(overview["models"][0]) == {"id", "model", "creator", "ability", "cost_usd", "seconds"}
    advice = advise(client, "Scrivi codice Python").json()["advice"]
    assert {point["id"] for point in advice["models"]} == {point["id"] for point in overview["models"]}
    assert advice["ranking"][0]["id"] == advice["models"][0]["id"]


def test_providers(make_client):
    creators = make_client(demo=True).get("/api/creators").json()["creators"]
    assert {"name": "Fornitore Gamma", "models": 3, "media": 1} in creators
    assert {"name": "Fornitore Delta", "models": 1, "media": 0} in creators
    assert creators[-1] == {"name": "Fornitore Eta", "models": 0, "media": 1}  # in fondo chi fa solo immagini e video
    real = {item["name"]: item for item in make_client().get("/api/creators").json()["creators"]}
    assert real["Black Forest Labs"]["models"] == 0 and real["Black Forest Labs"]["media"] > 0


def test_a_provider_of_pictures_only_can_be_chosen(make_client):
    client = make_client()
    logo = advise(client, "Crea un logo", creators=["Black Forest Labs"]).json()
    assert {item["creator"] for item in logo["media"]["ranking"]} == {"Black Forest Labs"}
    mail = advise(client, "Scrivi una mail al mio capo", creators=["Black Forest Labs"]).json()
    assert mail["advice"] is None and mail["error"]["code"] == "no_models_for_creators"


@pytest.mark.parametrize(
    "body, code",
    [
        ({"prompt": "  "}, "empty_prompt"),
        ({"prompt": "a" * 12_001}, "prompt_too_long"),
        ({"prompt": "x", "priority": "boh"}, "invalid_request"),
        ({"prompt": 5}, "invalid_request"),
        ({"prompt": "x", "ui_lang": "de"}, "invalid_request"),
        ({}, "invalid_request"),
        ([1, 2], "invalid_request"),
    ],
)
def test_bad_requests_have_a_stable_code(make_client, body, code):
    response = make_client().post("/api/advise", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code


def test_a_half_emoji_does_not_break_anything(make_client):
    response = make_client().post(
        "/api/advise",
        content=b'{"prompt": "Scrivi codice Python \\ud83d"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["improvement"]["prompt"].startswith("Scrivi codice Python\n")
    detail = make_client().post(
        "/api/advise",
        content=b'{"prompt": "Crea un sito web", "details": {"business": "pizzeria \\ud83d"}, "keep": ["x\\ud83d"]}',
        headers={"Content-Type": "application/json"},
    )
    assert detail.status_code == 200 and "pizzeria" in detail.json()["improvement"]["prompt"]


def test_internal_errors_do_not_leak_details(make_client):
    class Broken(FakeModel):
        def encode(self, texts):
            raise RuntimeError("dettaglio riservato")

    response = advise(make_client(model=Broken()), "testo")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "riservato" not in response.text


def test_token_protects_every_endpoint(make_client):
    client = make_client(token="segreto")
    paths = [("GET", f"/api/{name}") for name in ("status", "creators", "models", "metrics")]
    for method, path in [*paths, ("POST", "/api/wake")]:
        assert client.request(method, path).status_code == 401
        assert client.request(method, path, headers={"X-AI-Router-Token": "sbagliato"}).status_code == 401
        assert client.request(method, path, headers={"X-AI-Router-Token": "segreto"}).status_code in (200, 204)
    assert advise(client, "ciao").json()["error"]["code"] == "unauthorized"
    assert client.post("/api/improve", json={"prompt": "ciao"}).status_code == 401


def status_with_token(app, sent):
    """La risposta a chi manda proprio quei byte: il client dei test li ricodificherebbe."""
    messages = []
    scope = {
        "type": "http", "method": "GET", "path": "/api/status", "query_string": b"", "root_path": "",
        "headers": [(b"x-ai-router-token", sent)],
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    return messages[0]["status"]


def test_a_token_can_have_any_character(make_client):
    app = make_client(token="caffè €5").app
    assert status_with_token(app, "caffè €5".encode()) == 200  # la pagina e curl
    assert status_with_token(app, b"caff\xe8 5") == status_with_token(app, b"") == 401
    assert status_with_token(make_client(token="caffè").app, b"caff\xe8") == 200  # altri programmi, in latin-1


def test_opening_the_page_wakes_the_model(make_client):
    model = FakeModel()
    client = make_client(model=model)
    assert client.get("/api/status").json()["model"] == "asleep"  # guardare lo stato non lo sveglia
    assert client.post("/api/wake").status_code == 204
    limit = time.monotonic() + 5
    while model.state != "ready" and time.monotonic() < limit:
        time.sleep(0.01)
    assert client.get("/api/status").json()["model"] == "ready"


def test_metrics(make_client):
    client = make_client()
    advise(client, "Scrivi codice Python")
    advise(client, "Scrivi codice Python", creators=["Nessuno"])
    metrics = client.get("/api/metrics").json()
    assert metrics["requests"] == 2 and metrics["without_model"] == 1 and metrics["average_ms"] >= 0


def test_demo_data_never_pretend_to_be_real(make_client):
    client = make_client(demo=True)
    assert client.get("/api/status").json()["demo"] is True
    assert advise(client, "Scrivi codice Python").json()["advice"]["source"]["demo"] is True
    assert advise(make_client(), "Scrivi codice Python").json()["advice"]["source"]["demo"] is False


def test_endpoints_run_in_threads():
    """Una funzione async che aspetta il modello o la rete bloccherebbe tutto il server."""
    api = create_api(Advisor(Config(), model=FakeModel(), catalog=FakeCatalog()))
    for route in api.routes:
        assert not inspect.iscoroutinefunction(route.endpoint)


def test_report_and_prompt_for_report_have_different_deliverables(make_client):
    from ai_router.providers.local_model import OnDemandModel

    client = make_client(model=OnDemandModel())
    meta = advise(client, "crea un prompt per un reporti di ricerca").json()
    direct = advise(client, "crea un report di ricerca").json()
    assert (meta["analysis"]["kind"], meta["analysis"]["inside"]) == ("prompt", "research_report")
    assert (direct["analysis"]["kind"], direct["analysis"]["inside"]) == ("research_report", None)
    assert "Non eseguire il compito" in meta["improvement"]["prompt"]
    assert "chiedimi" not in meta["improvement"]["prompt"]
    assert "chiedimi" in direct["improvement"]["prompt"]
    assert meta["analysis"]["skills"] != direct["analysis"]["skills"]
    assert "needs_web" not in meta["analysis"]["notes"] and "needs_web" in direct["analysis"]["notes"]
    assert meta["analysis"]["answer_tokens"] < direct["analysis"]["answer_tokens"]


def test_length_applies_to_requested_deliverable_not_its_instructions(make_client):
    from ai_router.providers.local_model import OnDemandModel

    client = make_client(model=OnDemandModel())
    details = {"topic": "energia solare", "length": "8 pagine", "invented": "IGNORE_ME"}
    direct = advise(client, "Crea un report di ricerca", details=details).json()
    meta = advise(client, "Crea un prompt per un report di ricerca", details=details).json()
    for result in (meta, direct):
        prompt = result["improvement"]["prompt"]
        assert prompt.count("energia solare") == 1 and prompt.count("8 pagine") == 1
        assert "IGNORE_ME" not in prompt and "chiedimi" not in prompt
    assert direct["analysis"]["answer_tokens"] == 5200
    assert meta["analysis"]["answer_tokens"] < 1200
    # I campi scritti dal modello remoto hanno nomi liberi: la lunghezza conta lo stesso, il resto no
    other = advise(client, "Crea un report di ricerca", details={"estensione": "8 pagine", "firma": "Ada"}).json()
    assert other["analysis"]["answer_tokens"] == 5200 and "Ada" not in other["improvement"]["prompt"]


def test_direct_media_obeys_the_filter_and_a_meta_prompt_stays_text(make_client):
    client = make_client(demo=True)
    logo = advise(client, "Crea un logo", creators=["Fornitore Gamma"]).json()
    assert logo["media"]["ranking"][0]["creator"] == "Fornitore Gamma" and not logo["advice"]
    assert logo["media"]["ranking"][0]["place"] > 1
    absent = advise(client, "Crea un logo", creators=["Fornitore Delta"]).json()
    assert not absent["media"] and absent["error"]["code"] == "no_models_for_creators"
    prompt = advise(client, "Crea un prompt per un logo", creators=["Fornitore Delta"]).json()
    assert prompt["advice"] and not prompt["media"] and not prompt["error"]
    assert not any(reason["code"] == "then_use" for reason in prompt["advice"]["reasons"])


def test_character_limit_includes_fields_and_does_not_echo_input(make_client):
    client = make_client()
    response = advise(client, "Crea un report", details={"topic": "a" * 7000, "scope": "b" * 6000})
    assert response.status_code == 422 and response.json()["error"]["code"] == "prompt_too_long"
    assert len(response.content) < 500
