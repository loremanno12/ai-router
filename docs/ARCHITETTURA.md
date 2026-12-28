# AI Router: architettura e migrazione

## 1. Analisi della versione di partenza

La base era **FastAPI + React/Vite**, non NiceGUI. `router_main.main` leggeva la configurazione, `server.run` avviava Uvicorn e `_Server.startup` poteva aprire il browser del computer. Una SPA React montata su `/` chiamava sei route JSON. Il modello ONNX leggeva il testo localmente: nessun provider completava le richieste. Le sole connessioni esterne necessarie nell'uso normale erano i cataloghi di Artificial Analysis e Arena. Node serviva solo per la pagina.

| Punto originale | Problema concreto | Intervento |
| --- | --- | --- |
| `advisor.py: Advisor.advise`, `_models`, `_describe`, `_reasons` | Orchestrazione, dipendenze concrete, cache dei punteggi, testo e rappresentazione HTTP nello stesso modulo (372 righe). | Composizione in `bootstrap`, servizio di preparazione, selezione e presentazione distinti. |
| `analysis.py: TaskAnalyzer.numbers/analyze`, `deliverables.py: DeliverableReader.read` | Pesi, estrazione delle caratteristiche, grammatica bilingue e decisioni difficili da verificare isolatamente. | Encoder iniettato, tipi di richiesta, caratteristiche e grammatica separati. |
| `improver.py: Improver.improve` | 566 righe univano materiale citato, campi mancanti, anteprima, riconoscimento delle aggiunte precedenti e composizione. | `PromptFields`, `PromptSections` e `Improver`, collegati per composizione. |
| `catalog.py: ArtificialAnalysis._refresh`, `arena.py: Arena._save` | Tipi di dominio mescolati a HTTP; duplicazione della scrittura della cache. | Adapter di dati e scrittura atomica condivisa con temporanei univoci. |
| `useAdvisor.js: cancel/request`, `api.js: ask` | L'identificatore impediva risultati fuori ordine ma non annullava la fetch. Il token opzionale era nel bundle. | AbortController più controllo dell'ID, timeout esplicito e token runtime solo in memoria. |
| `ModelMap.jsx: draw` e avvio Windows | Geometria della mappa nel componente; installazioni sull'host e apertura automatica del browser. | Calcolo del layout in un modulo JS puro; deploy manuale headless. |

**Invarianti:** stesse route e stessi payload validi, formule e priorità, template IT/EN, ordine delle caratteristiche apprese, pesi ONNX, prezzi e fonti attribuite, filtro fornitori, fallback senza chiave, cache compatibile, nessun invio del prompt. Nessun riaddestramento e nessuna nuova dipendenza applicativa Python o JavaScript.

## 2. Struttura e responsabilità

```text
ai_router/
  main.py                  CLI headless e controllo della porta
  bootstrap.py             compone adapter reali o demo e servizi
  core/                    Config, percorsi, errori, log JSON, cache atomica
  domain/
    request.py, models.py, ratings.py       tipi e valori
    encoder.py, features.py, analysis.py    porta del modello e classificazione
    text.py, grammar.py, kinds.py, deliverables.py    lettura della richiesta
    prompt_fields.py, prompt_sections.py, improver.py
    skills.py, routing_policy.py            abilità e decisione
  providers/               Artificial Analysis, Arena, lettore ONNX locale, demo
  services/                ports, prompt, recommendations, presentation, advisor
  web/                     app FastAPI, route, errori e pagina statica di ripiego
  model/ e file JSON       risorse originali, non spostate per non rompere gli strumenti
frontend/src/
  components/              componenti React, incluso accesso opzionale
  state/                   stato impostazioni e ciclo di vita dello stato server
  map/                     coordinate della mappa, senza logica decisionale
  useAdvisor.js, api.js    stato di richiesta e trasporto JSON cancellabile
  clipboard.js, texts/     appunti e testi IT/EN
tests/, frontend/test/     test offline, contratti di livello e test JS
tools/                    manutenzione dati e modello, non eseguiti all'avvio
Dockerfile, compose.yaml, .dockerignore, pyproject.toml
```

**Contratti.** La UI invia `POST /api/advise` con `prompt`, `priority`, `creators`, `ui_lang`, `details`. Riceve `analysis`, `improvement`, `advice`, `media`, `error`: il prompt migliorato può essere disponibile anche senza consiglio. Un errore di richiesta usa lo stato HTTP appropriato e `{"error":{"code":"…","message":"…"}}`. `POST /api/wake` restituisce 204; `GET /api/status`, `/api/models`, `/api/creators`, `/api/metrics` mantengono il formato precedente. `/frontend` e `/frontend/` rimandano a `/`. Documentazione OpenAPI invariata.

`PromptService.prepare` usa solo l'encoder locale e produce un `PreparedPrompt`. `RecommendationService` accetta `CatalogSource.get/status` e `RatingsSource.get`; questi contratti non accettano testo utente. `AdviceService` coordina e mantiene metriche per processo. La cache della tabella delle abilità e i caricamenti concorrenti sono protetti da lock. Il tempo di inattività del modello decorre dalla fine del caricamento. I componenti React ricevono dati e callback: il disegno della frontiera non modifica il ranking.

## 3. Migrazione incrementale

| Passo | File/livello e modifica | Rischio | Verifica |
| --- | --- | --- | --- |
| 1 | Congelare esempi prima degli spostamenti; introdurre `core/` e avvio headless. | Modificare la semantica degli errori/config. | Test di configurazione, porta e pagina; 12 richieste su due cataloghi. |
| 2 | Estrarre `domain/` e `providers/`, lasciare le risorse nelle posizioni originali. | Cambiare ordine dei modelli, token o parole del meta-prompt. | Confronto integrale JSON, test skill/intent/policy, timeout e cache. |
| 3 | Collegare `services/`, `web/` e `bootstrap.py`, mantenere moduli di re-export per gli import storici principali. | Perdere la modalità demo, codici HTTP o compatibilità CLI. | TestClient, avvio reale su loopback, assenza di dipendenze tra livelli vietati. |
| 4 | Separare JS di stato, trasporto, mappa e appunti. Sostituire il token di build con token runtime. | Risposte in ritardo, perdita di focus o regressioni mobile. | Node, browser desktop/mobile, conferma copia/stato e prova di accesso protetto. |
| 5 | Build multistadio, allowlist del contesto e volume di cache. | Pubblicazione di dati privati, porta occupata, permessi sul volume. | Validazione Compose e controllo degli esclusi; smoke sul motore Docker del destinatario. |

## 4. Comportamenti deliberati e limiti

- Nessun SSE, WebSocket o streaming di completamenti: `/api/advise` produce **un solo documento JSON**. Nessun fallback fra LLM: qui non si eseguono i prompt.
- Artificial Analysis: timeout per pagina (20 s predefiniti); nuova prova dopo 15 s per problemi di rete, 60 s per errori di servizio, 600 s per altri errori; su 429 viene rispettato anche `Retry-After` numerico. Un catalogo già disponibile resta utilizzabile in caso di errore. Nessun reindirizzamento di una richiesta con chiave.
- Arena: timeout per pagina di 40 s, fino a 4 tentativi con pause di 10, 20, 30 s. Se l'aggiornamento fallisce resta la copia valida e si riprova non prima di 6 ore. Questi intervalli sono coperti da fake che non dormono e non accedono alla rete.
- ONNX Runtime 1.32 legge `ORT_DISABLE_TELEMETRY` durante l’import: il lettore locale e l’immagine la impostano prima, così la telemetria nativa resta disattivata anche con file system in sola lettura.
- Annullare una fetch elimina la richiesta superata dal client e impedisce che aggiorni la pagina. Non è una promessa di interrompere un'inferenza ONNX sincrona già partita sul server. Timeout del client: 90 s, con errore leggibile distinto dall'annullamento.
- Cambi di avvio: `OPEN_BROWSER` è ignorata, anche se presente con valore `true`; i batch Windows sono scorciatoie per Compose. `VITE_AI_ROUTER_TOKEN` non è più supportata. `AI_ROUTER_TOKEN` resta lato server e la UI protetta chiede il token per quella scheda. L'API continua ad accettare la stessa intestazione.
- Indirizzi personalizzati del catalogo: HTTPS senza credenziali o query nell'URL; HTTP solo su loopback per i test. La configurazione non finita viene riportata ai default. Gli import pubblici usati dalla precedente versione e dagli strumenti sono conservati; i metodi privati non sono un'API.

## 5. Checklist di verifica e ripristino

- Automatica: test Python e JS, lint, build SPA, timeout/backoff con rete simulata, protezione token, scrittura atomica e ripiego su dati locali, route e punteggi. Il controllo di parità locale utilizza 12 scenari su due cataloghi (demo e copia privata): si confronta l'intero JSON escludendo il solo timestamp di generazione del catalogo demo. Il fixture nel repository contiene **solo** gli esempi sintetici demo, mai la cache privata.
- Browser: prove su 320, 390, 1280 e 1536 px, campi, copia, selettori, attribuzioni e scan automatici di accessibilità. Uno scan automatico non sostituisce la verifica manuale con un lettore di schermo.
- Collaudo Docker eseguito su Docker 29.8.2 / Compose 5.6.0: build multistadio, stato `healthy`, utente 10001, root in sola lettura, porta solo su 127.0.0.1, risorse ONNX presenti, cache conservata dopo la ricreazione del container, due richieste del report e log JSON. Volumi e container di prova sono stati rimossi.
- Sul target Docker: avviare il motore Linux; dalla radice eseguire `docker compose up --build -d`, `docker compose ps`, aprire manualmente la pagina e provare le due frasi sul report. Eseguire `docker compose down`, poi `up -d` e verificare la persistenza della cache senza cancellare il volume. Su un altro computer, registry e mirror dei pacchetti possono comunque non essere raggiungibili.
- Rollback: fermare Compose senza `-v`. Estrarre la copia della versione precedente **in una cartella vuota**, non sopra quella nuova; ripristinare privatamente le proprie impostazioni solo se necessario. I backup di codice non contengono chiavi o cache. Nessuna pubblicazione su GitHub è automatica.
