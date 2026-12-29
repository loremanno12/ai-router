"""Finto server Artificial Analysis: modelli e numeri sono inventati.

Serve a provare anche lo scaricamento dei dati. Per vedere solo l'interfaccia
basta "python -m ai_router.main --demo". In un terminale:

    python tests/mock_artificial_analysis.py

e nel file .env:

    ARTIFICIAL_ANALYSIS_API_KEY=prova
    ARTIFICIAL_ANALYSIS_BASE_URL=http://127.0.0.1:8001/api/v2

La forma delle risposte è quella documentata su artificialanalysis.ai/data-api/docs.
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ai_router.providers.demo import MODELS, model_entry  # noqa: E402

PORT = 8001
PAGE_SIZE = 8


def page_body(page: int) -> dict:
    total_pages = -(-len(MODELS) // PAGE_SIZE)
    rows = MODELS[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
    return {
        "tier": "free",
        "intelligence_index_version": 5.1,
        "pagination": {
            "page": page,
            "page_size": PAGE_SIZE,
            "total_pages": total_pages,
            "has_more": page < total_pages,
        },
        "data": [model_entry(row) for row in rows],
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path != "/api/v2/language/models/free":
            self._send(404, {"error": "Not found"})
        elif not self.headers.get("x-api-key"):
            self._send(401, {"error": "Missing or invalid API key"})
        else:
            self._send(200, page_body(int(parse_qs(url.query).get("page", ["1"])[0])))

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Finto Artificial Analysis su http://127.0.0.1:{PORT}/api/v2 (Ctrl+C per uscire)")
    try:
        HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
