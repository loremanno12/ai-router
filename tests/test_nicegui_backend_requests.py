import importlib
import sys
import types

import pytest


@pytest.fixture()
def nicegui_app(monkeypatch):
    if "nicegui" not in sys.modules:
        mock_nicegui = types.ModuleType("nicegui")
        mock_ui = types.ModuleType("nicegui.ui")
        mock_app = types.ModuleType("nicegui.app")

        class _MockUI:
            @staticmethod
            def page(path):
                def decorator(func):
                    return func
                return decorator

            @staticmethod
            def add_head_html(html):
                pass

            @staticmethod
            def label(text):
                pass

            @staticmethod
            def run(**kwargs):
                pass

        class _MockApp:
            @staticmethod
            def mount(*args, **kwargs):
                pass

            @staticmethod
            def add_api_route(*args, **kwargs):
                pass

            @staticmethod
            def add_middleware(*args, **kwargs):
                pass

        mock_nicegui.ui = _MockUI()
        mock_nicegui.app = _MockApp()
        sys.modules["nicegui"] = mock_nicegui
        sys.modules["nicegui.ui"] = mock_ui
        sys.modules["nicegui.app"] = mock_app

    if "starlette" not in sys.modules:
        mock_starlette = types.ModuleType("starlette")
        mock_responses = types.ModuleType("starlette.responses")
        mock_staticfiles = types.ModuleType("starlette.staticfiles")

        class _JSONResponse:
            def __init__(self, content, status_code=200, headers=None):
                self.content = content
                self.status_code = status_code

        class _StaticFiles:
            def __init__(self, **kwargs):
                pass

            async def get_response(self, path, scope):
                return None

        mock_responses.JSONResponse = _JSONResponse
        mock_responses.FileResponse = lambda *a, **kw: None
        mock_staticfiles.StaticFiles = _StaticFiles
        mock_starlette.responses = mock_responses
        mock_starlette.staticfiles = mock_staticfiles
        sys.modules["starlette"] = mock_starlette
        sys.modules["starlette.responses"] = mock_responses
        sys.modules["starlette.staticfiles"] = mock_staticfiles

    if "starlette.middleware.cors" not in sys.modules:
        mock_cors = types.ModuleType("starlette.middleware.cors")
        mock_cors.CORSMiddleware = type("CORSMiddleware", (), {})
        sys.modules["starlette.middleware.cors"] = mock_cors

    if "starlette.requests" not in sys.modules:
        mock_req = types.ModuleType("starlette.requests")
        mock_req.Request = type("Request", (), {})
        sys.modules["starlette.requests"] = mock_req

    if "fastapi" not in sys.modules:
        mock_fastapi = types.ModuleType("fastapi")
        mock_fastapi.Request = type("Request", (), {})
        mock_fastapi.__path__ = []
        sys.modules["fastapi"] = mock_fastapi

        mock_fastapi_middleware = types.ModuleType("fastapi.middleware")
        mock_fastapi_middleware.__path__ = []
        sys.modules["fastapi.middleware"] = mock_fastapi_middleware

        mock_fastapi_cors = types.ModuleType("fastapi.middleware.cors")
        mock_fastapi_cors.CORSMiddleware = type("CORSMiddleware", (), {})
        sys.modules["fastapi.middleware.cors"] = mock_fastapi_cors

    module = importlib.import_module("nicegui_app")
    importlib.reload(module)
    monkeypatch.setattr(module, "config", object())
    monkeypatch.setattr(module, "model_cache", object())
    return module


def test_handle_backend_request_optimize(nicegui_app, monkeypatch):
    def fake_improve(prompt, config, target_model=None, **kwargs):
        assert prompt == "test prompt"
        return {"success": True, "improved_prompt": "prompt migliorato", "elapsed_time": 0.1}

    monkeypatch.setattr(nicegui_app, "improve_prompt_with_ollama", fake_improve)

    result = nicegui_app._handle_backend_request("optimize", {"prompt": "test prompt"})

    assert result["success"] is True
    assert result["optimized_prompt"] == "prompt migliorato"
    assert result["elapsed_time"] == 0.1


def test_handle_backend_request_route_simple(nicegui_app, monkeypatch):
    def fake_predict_model(prompt, config, model_cache):
        assert prompt == "route me"
        return {
            "success": True,
            "recommended_model": "qwen2.5:3b",
            "confidence": 0.87,
            "all_probabilities": {"qwen2.5:3b": 0.87, "gemma3:270m": 0.13},
            "reasons": ["match tecnico"],
            "ranking": [{"model": "qwen2.5:3b", "score": 0.87}],
            "error": None,
        }

    monkeypatch.setattr(nicegui_app, "predict_model", fake_predict_model)

    result = nicegui_app._handle_backend_request("route", {"prompt": "route me"})

    assert result["success"] is True
    assert result["recommended_model"] == "qwen2.5:3b"
    assert result["confidence"] == 0.87
    assert result["ranking"] == [{"model": "qwen2.5:3b", "score": 0.87}]
    assert result["error"] is None


def test_handle_backend_request_route_with_pipeline(nicegui_app, monkeypatch):
    def fake_pipeline(prompt, config, model_cache, preproc_mode="off", use_improver=False):
        assert preproc_mode == "light"
        assert use_improver is True
        return {
            "success": True,
            "initial_routing": {"recommended_model": "gemma3:270m", "confidence": 0.5, "all_probabilities": {}, "reasons": [], "ranking": []},
            "final_routing": {"recommended_model": "qwen2.5:3b", "confidence": 0.9, "all_probabilities": {}, "reasons": [], "ranking": []},
            "routing_changed": True,
            "preprocessed_prompt": "cleaned",
            "improved_prompt": "better",
            "error": None,
            "timing": {"total": 1.2},
        }

    monkeypatch.setattr(nicegui_app, "predict_with_pipeline", fake_pipeline)

    result = nicegui_app._handle_backend_request("route", {
        "prompt": "test",
        "preproc_mode": "light",
        "use_improver": True,
    })

    assert result["success"] is True
    assert result["recommended_model"] == "qwen2.5:3b"
    assert result["confidence"] == 0.9
    assert result["routing_changed"] is True
    assert result["preprocessed_prompt"] == "cleaned"
    assert result["improved_prompt"] == "better"
    assert result["timing"]["total"] == 1.2


def test_handle_backend_request_unknown_action(nicegui_app):
    result = nicegui_app._handle_backend_request("frobnicate", {})
    assert result["success"] is False
    assert "unknown action" in result["error"]


def test_handle_backend_request_optimize_empty_prompt(nicegui_app, monkeypatch):
    def fake_improve(prompt, config, target_model=None, **kwargs):
        return {"success": False, "improved_prompt": None, "error": "Il prompt non può essere vuoto", "elapsed_time": 0}

    monkeypatch.setattr(nicegui_app, "improve_prompt_with_ollama", fake_improve)

    result = nicegui_app._handle_backend_request("optimize", {"prompt": ""})

    assert result["success"] is False
    assert result["optimized_prompt"] is None
    assert "vuoto" in result["error"]


def test_handle_backend_request_route_failure(nicegui_app, monkeypatch):
    def fake_predict_model(prompt, config, model_cache):
        return {"success": False, "recommended_model": None, "confidence": None, "error": "routing non inizializzato"}

    monkeypatch.setattr(nicegui_app, "predict_model", fake_predict_model)

    result = nicegui_app._handle_backend_request("route", {"prompt": "test"})

    assert result["success"] is False
    assert result["recommended_model"] is None
    assert result["error"] == "routing non inizializzato"


def test_handle_backend_request_internal_error(nicegui_app, monkeypatch):
    def fake_predict_model(prompt, config, model_cache):
        raise RuntimeError("boom")

    monkeypatch.setattr(nicegui_app, "predict_model", fake_predict_model)

    result = nicegui_app._handle_backend_request("route", {"prompt": "test"})

    assert result["success"] is False
    assert result["error"] == "Errore interno del server"
