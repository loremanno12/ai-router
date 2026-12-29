"""Un finto Groq per provare la pagina senza chiave: python tests/mock_groq.py [porta]

Si usa con GROQ_BASE_URL=http://127.0.0.1:8099/openai/v1 e una GROQ_API_KEY qualsiasi. Risponde in un
secondo con un prompt di esempio. Per provare un guasto si aggiunge alla richiesta una di queste parole:
  #primo   il primo modello ha finito le richieste, scrive il secondo
  #limite  tutti i modelli hanno finito le richieste
  #chiave  la chiave non è accettata
  #lento   nessuno risponde in tempo
  #scarto  tutti rispondono con domande invece che con un prompt
"""
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8099

ANSWERS = {
    "ristor": (
        "Crea un sito web per il mio ristorante a Milano, il computer è lento.",
        "Crea il sito web del mio ristorante a Milano, [nome del locale], per far trovare menu e contatti e ricevere "
        "prenotazioni.\n\nPagine:\n- Home: tipo di cucina, tre foto e pulsante per prenotare\n- Menu: piatti divisi per portata, "
        "con prezzi e allergeni\n- Prenotazioni: data, ora, numero di persone e telefono\n- Contatti: indirizzo, mappa e "
        "orari ([giorni e orari di apertura])\n\nIl mio computer è lento: niente programmi da installare e niente librerie "
        "pesanti. Usa HTML, CSS e poco JavaScript in file separati, con immagini compresse e testi leggibili sul telefono.\n\n"
        "Consegna i file completi e i passaggi per metterli online gratis. Alla fine elenca che cosa devo sostituire: foto, "
        "testi, prezzi.",
    ),
    "": (
        None,
        "{request}\n\nScrivi il risultato completo, pronto da usare, per chi non conosce l'argomento. Dividilo in parti brevi, "
        "spiega le scelte che fai al posto mio e chiudi con le cose da controllare prima di usarlo.",
    ),
}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = body["model"]
        request = re.search(r"<request>\n(.*?)\n</request>", body["messages"][-1]["content"], re.DOTALL).group(1)
        print(model, len(request), "caratteri", flush=True)
        if "#primo" in request and "qwen" in model:
            return self.reply(429, {"error": {"message": "Rate limit reached"}}, {"retry-after": "5"})
        if "#limite" in request:
            return self.reply(429, {"error": {"message": "Rate limit reached"}}, {"retry-after": "5400"})
        if "#chiave" in request:
            return self.reply(401, {"error": {"message": "Invalid API Key"}})
        time.sleep(40 if "#lento" in request else 1.2)
        corrected, prompt = next(answer for word, answer in ANSWERS.items() if word in request.lower())
        if "#scarto" in request:
            prompt = "Che cosa vuoi ottenere? Per chi? Entro quando?"
        corrected = corrected or request[:1].upper() + request[1:]
        content = json.dumps({"corrected": corrected, "prompt": prompt.replace("{request}", corrected)}, ensure_ascii=False)
        self.reply(200, {
            "model": model, "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 350, "total_tokens": 1550},
        })

    def reply(self, status, body, headers=None):
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(payload)
        except ConnectionError:
            pass  # chi chiedeva si è stancato di aspettare

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
