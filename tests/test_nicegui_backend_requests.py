import importlib


def test_handle_backend_request_optimize(monkeypatch):
    nicegui_app = importlib.import_module("nicegui_app")

    def fake_improve(prompt, config, target_model=None, **kwargs):
        assert prompt == "test prompt"
        return {"success": True, "improved_prompt": "prompt migliorato", "elapsed_time": 0.1}

    monkeypatch.setattr(nicegui_app, "improve_prompt_with_ollama", fake_improve)
    monkeypatch.setattr(nicegui_app, "config", object())

    result = nicegui_app._handle_backend_request("optimize", {"prompt": "test prompt"})

    assert result["success"] is True
    assert result["optimized_prompt"] == "prompt migliorato"
    assert result["elapsed_time"] == 0.1
