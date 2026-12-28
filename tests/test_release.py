"""Contratti osservabili prima e dopo la riorganizzazione. Tutto offline."""
import json
import logging
from pathlib import Path

import pytest

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.core.logging import EventFormatter
from ai_router.core.storage import read_json, write_json
from ai_router.providers.arena import Arena

CASES = json.loads((Path(__file__).parent / "fixtures" / "advice_demo.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def demo():
    return Advisor(Config(demo=True))


@pytest.mark.parametrize("case", CASES, ids=[case["request"]["prompt"][:48] for case in CASES])
def test_saved_advice_contract(case, demo):
    result = demo.advise(**case["request"])
    assert {"analysis", "advice", "media", "improvement", "error"} == result.keys()
    for name in ("kind", "inside", "task"):
        assert result["analysis"][name] == case[name]
    ranking = result["advice"] or result["media"]
    assert (ranking["ranking"][0]["model"] if ranking else None) == case["model"]
    assert (result["error"]["code"] if result["error"] else None) == case["error"]
    assert result["improvement"]["prompt"] == case["prompt"]


@pytest.mark.parametrize("address", ["http://example.test", "https://user:pass@example.test", "bad", "https://example.test/?key=x"])
def test_remote_services_need_https_without_credentials(address):
    for name in ("aa_base_url", "groq_base_url"):
        with pytest.raises(ValueError):
            Config(**{name: address})


def test_writer_settings_come_from_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", " chiave-riservata ")
    monkeypatch.setenv("GROQ_MODELS", "uno/a, due/b ,,uno/a")
    monkeypatch.setenv("GROQ_BASE_URL", "http://127.0.0.1:8099/openai/v1/")
    config = Config.from_env(env_file=tmp_path / "absent")
    assert config.groq_api_key == "chiave-riservata" and "riservata" not in repr(config)
    assert config.groq_models == ("uno/a", "due/b") and config.groq_base_url == "http://127.0.0.1:8099/openai/v1"
    monkeypatch.setenv("GROQ_MODELS", " , ")
    assert Config.from_env(env_file=tmp_path / "absent").groq_models == Config().groq_models


@pytest.mark.parametrize("name", ["nan", "inf", "-inf"])
def test_nonfinite_settings_use_defaults(monkeypatch, tmp_path, name):
    monkeypatch.setenv("MODEL_IDLE_MINUTES", name)
    assert Config.from_env(env_file=tmp_path / "absent").model_idle_minutes == 5


def test_atomic_cache_preserves_last_good_file_on_failure(tmp_path, monkeypatch):
    path = tmp_path / "cache.json"
    write_json(path, {"good": True})

    def full_disk(source, destination):
        raise OSError("disco pieno")

    monkeypatch.setattr("ai_router.core.storage.os.replace", full_disk)
    with pytest.raises(OSError, match="disco pieno"):
        write_json(path, {"good": False})
    assert read_json(path) == {"good": True}
    assert list(tmp_path.iterdir()) == [path]


def test_log_is_json_and_does_not_add_private_exception_details():
    failure = ValueError("private test input")
    record = logging.LogRecord("router", logging.ERROR, __file__, 1, "Operazione fallita", (), (ValueError, failure, None))
    payload = json.loads(EventFormatter().format(record))
    assert payload["message"] == "Operazione fallita" and payload["exception"] == "ValueError"
    assert "private test input" not in str(payload)


def test_arena_timeout_is_bounded_and_falls_back(tmp_path):
    import requests

    attempts, delays, pending = [], [], []

    def timeout(url, *, params, timeout):
        attempts.append(timeout)
        raise requests.Timeout()

    client = Arena(tmp_path / "ratings.json", timeout=3, get=timeout, sleep=delays.append,
                   clock=lambda: 10**10, run_later=pending.append)
    before = client.get()
    pending.pop()()
    assert attempts == [3, 3, 3, 3] and delays == [10, 20, 30]
    assert client.get() is before and not pending


@pytest.mark.parametrize("setting", [{"port": 0}, {"port": 8000.5}, {"top_models": 0}, {"cpu_threads": True}])
def test_direct_configuration_rejects_invalid_values(setting):
    with pytest.raises(ValueError):
        Config(**setting)


def test_advice_is_one_json_document_not_a_stream(demo):
    from fastapi.testclient import TestClient

    from ai_router.web.app import create_app

    with TestClient(create_app(demo.config, demo)) as client:
        response = client.post("/api/advise", json={"prompt": "Crea un report di ricerca"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.json()["advice"]["ranking"]


def test_local_model_disables_runtime_telemetry_before_import(monkeypatch):
    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    from ai_router.providers.local_model import OnDemandModel

    assert OnDemandModel().count_tokens("ciao mondo") > 0
    import os

    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"


def test_api_logs_hide_unknown_paths_and_values(demo, caplog):
    from fastapi.testclient import TestClient

    from ai_router.web.app import create_app

    private = "testo-privato-nella-url"
    with caplog.at_level(logging.INFO), TestClient(create_app(demo.config, demo)) as client:
        client.get(f"/api/{private}")
        client.post("/api/advise", json={"prompt": private, "priority": private})
    # Il client HTTP di pytest ha log propri; qui si controlla il processo server.
    entries = [
        EventFormatter().format(record)
        for record in caplog.records if record.name.startswith("ai_router.")
    ]
    assert any('"status": 422' in entry for entry in entries)
    assert all(private not in entry for entry in entries)
