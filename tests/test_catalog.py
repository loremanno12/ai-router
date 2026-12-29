"""Catalogo Artificial Analysis: lettura dei dati, copia locale, errori."""
import json

import pytest
import requests
from mock_artificial_analysis import page_body

from ai_router.core.errors import CatalogError
from ai_router.providers import artificial_analysis
from ai_router.providers.artificial_analysis import ArtificialAnalysis, build_catalog, parse_model
from ai_router.providers.demo import MODELS, model_entry

COMPLETE = ("Atlante 5 (Max)", "Fornitore Alfa", 60, 62, 5.0, 25.0, 100, 2.0, 120.0)
HOUR = 3600


class Response:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError("non è JSON")
        return self._body


class FakeApi:
    """Sostituisce requests.get e tiene conto delle chiamate."""

    def __init__(self):
        self.calls = []
        self.answer = lambda page: Response(body=page_body(page))

    def __call__(self, url, params, headers, timeout, allow_redirects):
        self.calls.append({"url": url, "key": headers["x-api-key"], "redirects": allow_redirects})
        return self.answer(params["page"])


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture()
def api():
    return FakeApi()


@pytest.fixture()
def clock():
    return Clock()


@pytest.fixture()
def make_catalog(tmp_path, api, clock):
    def make(key="chiave"):
        return ArtificialAnalysis(
            key,
            "https://esempio.test/api/v2",
            tmp_path / "data" / "catalogo.json",
            24,
            get=api,
            clock=clock,
            run_later=lambda work: work(),
        )

    return make


def test_parse_model_reads_documented_fields():
    model = parse_model(model_entry(COMPLETE))
    assert (model.name, model.creator, model.family) == ("Atlante 5 (Max)", "Fornitore Alfa", "Atlante 5")
    assert model.indices["intelligence"] == 60
    assert model.indices["engineering"] == 62
    assert (model.price_input, model.price_output) == (5.0, 25.0)


def test_technical_notes_are_left_out_of_the_name():
    names = {
        "Claude Opus 5.6 (Max, Default Fallback)": "Claude Opus 5.6 (Max)",
        "Modello 7 (Default Fallback)": "Modello 7",
        "Modello 7 (Non-reasoning)": "Modello 7 (Non-reasoning)",
    }
    for original, clean in names.items():
        assert parse_model(model_entry((original, *COMPLETE[1:]))).name == clean


def test_reasoning_tokens_come_from_measured_times():
    visible = parse_model(model_entry(COMPLETE))
    assert visible.typical_reasoning_tokens == pytest.approx((120 - 2) * 100)
    # Ragionamento non trasmesso: primo token = primo token di risposta, ma il lavoro c'è stato
    hidden = parse_model(model_entry(("H", "F", 56, 58, 8, 40, 50, 90.0, 90.0)))
    assert hidden.typical_reasoning_tokens == pytest.approx((90 - 3.5) * 50)
    # Se il nome dice che ragiona, bastano pochi secondi in più del normale per accorgersene
    levelled = parse_model(model_entry(("L (Medium)", "F", 48, 50, 2, 10, 75, 2.5, 2.5)))
    assert levelled.typical_reasoning_tokens == pytest.approx(1.5 * 75)
    plain = parse_model(model_entry(("P (Non-reasoning)", "F", 48, 50, 2, 10, 75, 2.5, 2.5)))
    assert plain.typical_reasoning_tokens == 0
    direct = parse_model(model_entry(("D", "F", 9, 8, 0.1, 0.2, 150, 0.6, 0.6)))
    assert direct.typical_reasoning_tokens == 0


@pytest.mark.parametrize(
    "section, field",
    [
        ("evaluations", "artificial_analysis_intelligence_index"),
        ("pricing", "price_1m_input_tokens"),
        ("pricing", "price_1m_output_tokens"),
        ("performance_v3", "mean_output_tokens_per_second"),
        ("performance_v3", "mean_time_to_first_answer_token_seconds"),
    ],
)
def test_models_without_essential_data_are_skipped(section, field):
    entry = model_entry(COMPLETE)
    entry[section][field] = None
    assert parse_model(entry) is None


def test_missing_performance_and_speed_zero_are_skipped():
    entry = model_entry(COMPLETE)
    entry["performance_v3"] = None
    assert parse_model(entry) is None
    entry = model_entry(COMPLETE)
    entry["performance_v3"]["mean_output_tokens_per_second"] = 0
    assert parse_model(entry) is None


def test_downloads_every_page_with_the_key(make_catalog, api):
    catalog = make_catalog().get()
    assert len(api.calls) == 2
    assert all(call["key"] == "chiave" and call["redirects"] is False for call in api.calls)
    assert api.calls[0]["url"] == "https://esempio.test/api/v2/language/models/free"
    assert len(catalog.models) == len(MODELS) - 2
    assert catalog.skipped == 2
    assert catalog.index_version == 5.1
    assert {"name": "Fornitore Gamma", "models": 3} in catalog.creators()


def test_local_copy_avoids_new_requests(make_catalog, api, clock):
    make_catalog().get()
    clock.now += 23 * HOUR
    assert make_catalog().get().models
    assert len(api.calls) == 2


def test_expired_copy_is_used_at_once_and_updated_meanwhile(make_catalog, api, clock):
    make_catalog().get()
    clock.now += 25 * HOUR
    catalog = make_catalog()
    assert catalog.get().fetched_at == clock.now - 25 * HOUR  # risposta immediata con i dati vecchi
    assert catalog.get().fetched_at == clock.now  # intanto sono stati aggiornati
    assert not catalog.get().stale
    assert len(api.calls) == 4


@pytest.fixture()
def slow_catalog(tmp_path, api, clock, monkeypatch):
    """Un catalogo i cui scaricamenti restano in sospeso, e l'elenco di quelli da far finire."""
    monkeypatch.setattr(artificial_analysis, "PATIENCE_SECONDS", 0.01)
    pending = []
    path = tmp_path / "data" / "catalogo.json"
    return ArtificialAnalysis("k", "https://esempio.test", path, 24, get=api, clock=clock, run_later=pending.append), pending


def code_of(call):
    with pytest.raises(CatalogError) as error:
        call()
    return error.value.code


def test_only_one_update_runs_at_a_time(make_catalog, slow_catalog, clock):
    make_catalog().get()
    clock.now += 25 * HOUR
    catalog, pending = slow_catalog
    for _ in range(5):
        catalog.get()
    assert len(pending) == 1
    pending[0]()
    assert catalog.get().fetched_at == clock.now


def test_the_first_data_do_not_keep_anyone_waiting(slow_catalog, api):
    catalog, pending = slow_catalog
    assert [code_of(catalog.get) for _ in range(3)] == ["starting"] * 3 and len(pending) == 1
    assert catalog.status()["available"] is False and catalog.status()["error_code"] is None
    pending[0]()
    assert catalog.get().models and catalog.status()["available"] is True


def test_a_new_attempt_hides_the_error_of_the_last_one(slow_catalog, api, clock):
    catalog, pending = slow_catalog
    api.answer = lambda page: _raise(requests.ConnectionError())
    assert code_of(catalog.get) == "starting"
    pending.pop()()
    assert code_of(catalog.get) == catalog.status()["error_code"] == "network_error" and not pending  # riposa
    clock.now += 16
    assert code_of(catalog.get) == "starting" and catalog.status()["error_code"] is None
    api.answer = lambda page: Response(body=page_body(page))
    pending.pop()()
    assert catalog.get().models


def test_failed_update_keeps_old_data_and_waits_before_retrying(make_catalog, api, clock):
    make_catalog().get()
    clock.now += 25 * HOUR
    api.answer = lambda page: Response(status=500)
    catalog = make_catalog()
    catalog.get()
    assert catalog.get().stale
    assert len(api.calls) == 3
    assert catalog.status()["stale"] and catalog.status()["error_code"] == "service_error"

    clock.now += HOUR
    api.answer = lambda page: Response(body=page_body(page))
    catalog.get()
    assert not catalog.get().stale
    assert catalog.status()["error_code"] is None


def test_when_the_network_comes_back_data_arrive_soon(make_catalog, api, clock):
    api.answer = lambda page: _raise(requests.ConnectionError())
    catalog = make_catalog()
    with pytest.raises(CatalogError):
        catalog.get()
    api.answer = lambda page: Response(body=page_body(page))
    clock.now += 20
    assert catalog.get().models


def test_rate_limit_respects_retry_after(make_catalog, api, clock):
    api.answer = lambda page: Response(status=429, headers={"Retry-After": "7200"})
    catalog = make_catalog()
    for _ in range(3):
        with pytest.raises(CatalogError) as error:
            catalog.get()
        assert error.value.code == "rate_limited"
    clock.now += HOUR
    with pytest.raises(CatalogError):
        catalog.get()
    assert len(api.calls) == 1


def _raise(error):
    raise error


@pytest.mark.parametrize(
    "answer, code",
    [
        (lambda page: Response(status=401), "invalid_api_key"),
        (lambda page: Response(status=403), "invalid_api_key"),
        (lambda page: Response(status=302), "service_error"),
        (lambda page: Response(body=None), "invalid_response"),
        (lambda page: Response(body={"data": "?"}), "invalid_response"),
        (lambda page: Response(body={"data": [], "pagination": "?"}), "invalid_response"),
        (lambda page: Response(body=[1, 2]), "invalid_response"),
        (lambda page: Response(body={"data": []}), "empty_catalog"),
        (lambda page: _raise(requests.ConnectionError()), "network_error"),
        (lambda page: _raise(requests.Timeout()), "network_error"),
    ],
)
def test_errors_have_a_stable_code(make_catalog, api, answer, code):
    api.answer = answer
    with pytest.raises(CatalogError) as error:
        make_catalog().get()
    assert error.value.code == code


def test_missing_key_makes_no_request(make_catalog, api):
    with pytest.raises(CatalogError) as error:
        make_catalog(key="").get()
    assert error.value.code == "missing_api_key"
    assert api.calls == []


def test_repeated_errors_do_not_share_the_same_exception(make_catalog):
    catalog = make_catalog(key="")
    errors = []
    for _ in range(3):
        with pytest.raises(CatalogError) as error:
            catalog.get()
        errors.append(error.value)
    assert len({id(error) for error in errors}) == 3


def test_damaged_local_copy_is_replaced(make_catalog, tmp_path):
    path = tmp_path / "data" / "catalogo.json"
    path.parent.mkdir()
    path.write_text("{ rotto", encoding="utf-8")
    assert make_catalog().get().models
    assert json.loads(path.read_text(encoding="utf-8"))["data"]


def test_local_copy_does_not_contain_the_key(make_catalog, tmp_path):
    make_catalog(key="segreta-123").get()
    assert "segreta-123" not in (tmp_path / "data" / "catalogo.json").read_text(encoding="utf-8")


def test_unknown_payload_is_rejected():
    with pytest.raises(CatalogError):
        build_catalog({"data": None})
