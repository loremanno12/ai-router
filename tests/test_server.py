"""Impostazioni, pagina web e porta."""
import socket

import pytest
from fastapi.testclient import TestClient

from ai_router.bootstrap import Advisor
from ai_router.core.config import Config
from ai_router.main import port_is_free
from ai_router.web.app import create_app


@pytest.fixture()
def make_client(tmp_path):
    def make(with_page=True):
        if with_page:
            (tmp_path / "assets").mkdir()
            (tmp_path / "index.html").write_text("pagina", encoding="utf-8")
            (tmp_path / "assets" / "app-123.js").write_text("1", encoding="utf-8")
        config = Config(demo=True)
        return TestClient(create_app(config, Advisor(config), build=tmp_path))

    return make


def test_page_and_files(make_client):
    client = make_client()
    page = client.get("/")
    assert page.text == "pagina" and page.headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/assets/app-123.js").headers["cache-control"]
    assert client.get("/api/status").json()["demo"] is True
    assert client.get("/.env").status_code == 404


def test_the_api_docs_are_only_where_no_token_is_needed(tmp_path):
    for token, status in (("", 200), ("codice", 404)):
        config = Config(demo=True, api_token=token)
        client = TestClient(create_app(config, Advisor(config), build=tmp_path))
        assert {client.get(path).status_code for path in ("/api/docs", "/api/openapi.json")} == {status}


def test_old_address_still_works(make_client):
    assert make_client().get("/frontend/").text == "pagina"


def test_page_not_built_yet(make_client):
    response = make_client(with_page=False).get("/")
    assert response.status_code == 503 and "npm run build" in response.text


def test_busy_port_is_recognised():
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        assert not port_is_free("127.0.0.1", port)
    assert port_is_free("127.0.0.1", port)


@pytest.fixture()
def env_file(tmp_path, monkeypatch):
    # setenv prima di leggere il file: così monkeypatch rimette tutto com'era
    for name in ("ARTIFICIAL_ANALYSIS_API_KEY", "SERVER_PORT", "CPU_THREADS", "MODEL_IDLE_MINUTES", "LOG_LEVEL"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    return tmp_path / ".env"


def test_env_file_saved_with_a_bom(env_file):
    env_file.write_bytes(b"\xef\xbb\xbfARTIFICIAL_ANALYSIS_API_KEY=abc123\r\nMODEL_IDLE_MINUTES=2.5\r\n")
    config = Config.from_env(env_file=env_file)
    assert config.aa_api_key == "abc123" and config.model_idle_minutes == 2.5
    assert "abc123" not in repr(config)


def test_wrong_values_fall_back_to_the_default(env_file):
    env_file.write_text("SERVER_PORT=abc\nCPU_THREADS=-3\nLOG_LEVEL=boh\n", encoding="utf-8")
    config = Config.from_env(env_file=env_file)
    assert (config.port, config.cpu_threads, config.log_level) == (7860, 1, "INFO")


def test_demo_flag(env_file):
    assert Config.from_env(demo=True, env_file=env_file).demo is True
    assert Config.from_env(env_file=env_file).demo is False
