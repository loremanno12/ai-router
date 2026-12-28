"""Confini tra livelli, contratti verso la pagina e regole del deploy."""
import ast
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "ai_router"
SOURCES = sorted(path for path in PACKAGE.rglob("*.py") if "__pycache__" not in path.parts)
FORBIDDEN = {
    "domain": {"fastapi", "requests", "uvicorn", "onnxruntime", "ai_router.services", "ai_router.web", "ai_router.providers"},
    "services": {"fastapi", "requests", "uvicorn", "onnxruntime", "ai_router.web", "ai_router.providers"},
    "providers": {"fastapi", "uvicorn", "ai_router.services", "ai_router.web"},
    "web": {"requests", "onnxruntime", "ai_router.providers", "ai_router.bootstrap"},
    "core": {"fastapi", "requests", "uvicorn", "onnxruntime", "ai_router.domain", "ai_router.services", "ai_router.web", "ai_router.providers"},
}


def imported_modules(path: Path) -> set[str]:
    module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
    package = module.rsplit(".", 1)[0]
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package.split(".")
            if node.level:
                base = base[: len(base) - node.level + 1]
                found.add(".".join([*base, *(node.module or "").split(".")]).strip("."))
            else:
                found.add(node.module or "")
    return found


@pytest.mark.parametrize("path", SOURCES, ids=lambda path: path.relative_to(ROOT).as_posix())
def test_layers_depend_only_inwards(path):
    layer = path.relative_to(PACKAGE).parts[0]
    forbidden = FORBIDDEN.get(layer, set())
    imported = imported_modules(path)
    assert not {name for name in imported for blocked in forbidden if name == blocked or name.startswith(blocked + ".")}


@pytest.mark.parametrize("path", SOURCES, ids=lambda path: path.relative_to(ROOT).as_posix())
def test_modules_stay_small_and_headless(path):
    content = path.read_text(encoding="utf-8")
    assert len(content.splitlines()) <= 300
    assert "webbrowser" not in content and "<script" not in content.lower()


def test_every_backend_error_has_two_user_messages():
    pattern = re.compile(r'(?:CatalogError|ApiError)\((?:\d+,\s*)?"([a-z_]+)"|return "([a-z_]+)", "')
    codes = {match for path in SOURCES for pair in pattern.findall(path.read_text(encoding="utf-8")) for match in pair if match}
    codes |= {"missing_api_key", "server_unreachable", "request_timeout", "internal_error"}
    for language in ("it", "en"):
        texts = json.loads((ROOT / "frontend" / "src" / "texts" / f"{language}.json").read_text(encoding="utf-8"))
        missing = codes - set(texts["errors"]) - {"missing_api_key"}
        assert not missing, (language, sorted(missing))
        assert texts["setup"]["title"]


def test_deployment_does_not_package_private_or_generated_files():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ignored[0] == "**"
    for private in ("**/.env*", "**/data/", "**/node_modules/", "**/artificial_analysis.json"):
        assert private in ignored
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    assert '"127.0.0.1:${SERVER_PORT:-7860}:7860"' in compose and "read_only: true" in compose
    assert "ARTIFICIAL_ANALYSIS_API_KEY=" not in compose
    docker = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "USER 10001:10001" in docker and "COPY .env" not in docker
