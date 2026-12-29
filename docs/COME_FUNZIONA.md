# Come funziona AI Router

AI Router corregge e completa una richiesta per un assistente AI e consiglia il modello con cui usarla. **Non esegue il prompt.** Il consiglio si calcola nel container; il prompt migliorato lo scrive un modello linguistico su Groq oppure, senza chiave o quando le richieste gratuite sono finite, il programma da solo.

| Domanda | Risposta breve |
| --- | --- |
| Usa un LLM? | Sì, per una cosa sola: **scrivere il prompt**. È remoto, su [Groq](https://groq.com/), e serve una chiave gratuita. Non sceglie il modello da consigliare. |
| Quali modelli? | Su Groq: **Qwen 3.8 27B**, poi **GPT-OSS 120B**, poi **GPT-OSS 20B**. Nel container: un **modello di embedding** (38 MB) che riconosce il tipo di lavoro e un **modello linguistico bidirezionale** (84 MB con il vocabolario) che dice quale parola sta meglio in una frase. |
| E se Groq non risponde? | Il prompt nasce da regole e testi scritti a mano, dopo la correzione locale di refusi e maiuscole. La pagina dice perché. |
| Come viene scelto il modello consigliato? | Con una formula: abilità nelle competenze richieste, costo e tempo stimati, priorità scelta. Stessi dati e stessa richiesta danno sempre lo stesso risultato. |
| Che cosa esce dal computer? | **Con la chiave di Groq, il testo della richiesta** e l'inizio del materiale incollato. Poi il download del catalogo di [Artificial Analysis](https://artificialanalysis.ai/) (con la chiave, una volta al giorno) e delle classifiche di [Arena](https://arena.ai/leaderboard) (senza chiave, una volta alla settimana). |

## 1. Struttura

```mermaid
flowchart LR
    U[Browser<br/>React] -->|POST /api/advise<br/>POST /api/improve| W[web<br/>FastAPI]
    W --> S[services<br/>AdviceService]
    S --> G[WritingService<br/>chiede il prompt una volta<br/>e lo ricorda]
    S --> P[PromptService<br/>correzioni, risultato,<br/>analisi, prompt di riserva]
    S --> R[RecommendationService<br/>abilità, costi, scelta]
    P --> D[(domain<br/>regole e formule)]
    R --> D
    P --> J[providers/word_judge<br/>sceglie la parola giusta]
    P --> M[providers/local_model<br/>legge la richiesta]
    G --> D
    G --> GR[providers/groq<br/>un modello dopo l'altro]
    GR -->|HTTPS, chiave,<br/>testo della richiesta| GRE[(Groq)]
    R --> AA[providers/artificial_analysis]
    R --> AR[providers/arena]
    AA -->|HTTPS, chiave| AAE[(Artificial Analysis)]
    AR -->|HTTPS| HF[(Arena su Hugging Face)]
```

| Cartella | Responsabilità | Può usare |
| --- | --- | --- |
| `ai_router/web` | Route HTTP, validazione, errori, pagina | `services` |
| `ai_router/services` | Coordina una richiesta; contratti in `ports.py` | `domain` |
| `ai_router/domain` | Regole e formule: refusi, maiuscole, risultato richiesto, analisi, prompt, che cosa mandare al modello remoto e che cosa accettare, abilità, scelta | `core` e i file in `resources` |
| `ai_router/providers` | Groq, modelli ONNX, Artificial Analysis, Arena, dati demo | `domain`, `core` |
| `ai_router/core` | Configurazione, log, cache su disco, caricamento e rilascio della memoria | libreria standard |
| `ai_router/resources` | Modelli, vocabolario, classifiche e testi | — |
| `frontend/src` | Pagina: stato, richieste annullabili, presentazione | API JSON |
| `tools` | Rigenerano modelli, vocabolario e classifiche; non servono per usare il programma | — |

`main.py` avvia il server e `bootstrap.py` collega le parti. Le regole tra livelli e il limite di 300 righe per file sono controllati da `tests/test_architecture.py`.

**API.** `POST /api/advise` riceve `prompt`, `priority`, `creators`, `ui_lang`, `details`, `keep` (le parole da non correggere) e `accept` (le correzioni proposte che chi scrive ha scelto, per esempio `{"mtuo": "mutuo"}`) e restituisce un solo documento JSON con `analysis`, `improvement` (il prompt, le correzioni fatte in `corrections` e quelle solo proposte in `suggestions`), `advice`, `media` ed `error`: il prompt composto dal programma arriva subito, anche se manca il consiglio. `POST /api/improve` riceve `prompt`, `ui_lang`, `details`, `keep` e `accept` e restituisce `improvement`, scritto dal modello remoto, e `writer`: chi lo ha scritto oppure perché non ha potuto e quando si può riprovare. `POST /api/wake` prepara i modelli mentre scrivi. `GET /api/status`, `/api/models`, `/api/creators` e `/api/metrics` descrivono lo stato; i fornitori hanno il numero di modelli di testo (`models`) e di immagini e video (`media`). Gli errori hanno la forma `{"error": {"code": "…", "message": "…"}}`. La documentazione interattiva è in `/api/docs`, spenta se c'è un `AI_ROUTER_TOKEN`: il browser non potrebbe mandarlo.

## 2. Percorso di una richiesta

La pagina fa due domande insieme: il **consiglio**, che arriva subito, e il **prompt** al modello remoto (sezione 4), che arriva appena è scritto. Mentre ritocchi il testo si ripete solo la prima, che si calcola qui e non costa niente; la seconda riparte quando premi **Consiglia**. Questo è il percorso del consiglio e del prompt di riserva:

1. **Pulizia** (`domain/text.py`): codifica, spazi e abbreviazioni come `xke`. Riconosce italiano o inglese.
2. **Refusi e maiuscole** (`domain/doubts.py`, `domain/certainty.py`, `domain/spelling.py`, `domain/capitals.py`): vedi sotto.
3. **Risultato richiesto** (`domain/deliverables.py`, `domain/grammar.py`): cerca il verbo e il nome del risultato tra **63 tipi** e oltre 1.000 nomi. Distingue «crea un report» da «crea un prompt per un report».
4. **Analisi** (`domain/analysis.py`, `domain/features.py`): il modello di embedding trasforma il testo in 768 numeri; un classificatore addestrato per questo progetto ne ricava tipo di lavoro, difficoltà e lunghezza della risposta.
5. **Prompt di riserva** (`domain/improver.py` e vicini): conserva il testo e aggiunge le parti mancanti.
6. **Scelta del modello** (`domain/skills.py`, `domain/routing_policy.py`): confronta tutto il catalogo con la stessa formula.

## 3. Correzione locale di refusi e maiuscole

Serve all'analisi della richiesta e al prompt di riserva. Quando il prompt lo scrive il modello remoto, le correzioni mostrate nella pagina sono le sue.

```mermaid
flowchart LR
    T["il mio computer e lentto"] --> V[Vocabolario<br/>585.000 parole]
    V -->|non esiste, somiglia a:<br/>lento, letto…| C[Domande con<br/>un posto vuoto]
    V -->|esiste, ma si confonde:<br/>e / è| C
    C --> L[Modello linguistico<br/>quanto è probabile<br/>ogni alternativa?]
    L -->|sicura| O["il mio computer è lento"]
    L -->|incerta, come «mtuo»| P["Da controllare:<br/>mutuo? muto?"]
```

1. Il **vocabolario** trova le parole che non esistono e propone fino a sei alternative simili, pesate per frequenza e per tipo di errore: una doppia, un accento o un suono che si confonde (`squola`, `consilio`) sono più probabili di due lettere sbagliate.
2. Aggiunge le parole che esistono ma si confondono: `e`/`è`, `a`/`ha`, `anno`/`hanno`, `un idea`/`un'idea`.
3. Il **modello** legge la frase nei due sensi con la parola nascosta e dice quanto è probabile ogni alternativa.
4. **Quanto è sicuro** (`domain/certainty.py`): la parola si corregge solo se un'alternativa convince molto più di ciò che è scritto e stacca le altre. Se è soltanto probabile la parola resta com'è e la pagina la mostra in **Da controllare**, con al massimo due alternative da scegliere con un clic. Se nessuna convince è quasi sempre un nome, e non si chiede niente.

| Che cosa cambia | Quanto deve convincere |
| --- | --- |
| Una doppia o un accento | poco: quasi nessun nome differisce solo per questo |
| Una lettera in una parola lunga, o uno spazio dimenticato («nonho») | abbastanza |
| Una lettera in una parola corta | molto: «mtuo» può essere «mutuo» o «muto» |
| Due lettere | moltissimo |
| Due parole piene attaccate, come «stackblitz» | si propone soltanto: di solito è un nome |

Una parola dubbia non peggiora il consiglio: il prompt resta com'è scritto, ma l'analisi legge la richiesta con l'alternativa più probabile, quindi «un mtuo a tasso fisso» è già una domanda di finanza.

Il modello **non può scrivere altro**: sceglie soltanto tra parole simili a quella scritta, quindi non può aggiungere, togliere o tradurre, né rispondere alla richiesta. La pagina mostra ogni correzione e con un clic la annulla.

Per le **maiuscole** un elenco (`capitals.json`) dice come si scrivono circa 1.100 nomi di persone, luoghi, marchi e sigle. Se la parola ha anche un altro significato decide il modello leggendo la frase: «un vestito rosa per Rosa», «la potenza di un motore» ma «un giorno a Potenza». Lo stesso vale per i cognomi dopo un nome e per le parole rare fuori elenco. Le frasi scritte tutte in maiuscolo tornano normali.

Restano invariati codice, indirizzi, citazioni, il materiale sotto la richiesta e il testo di chi chiede di correggere errori. Se il dispositivo è lento, dopo 5 secondi le parole che restano le decide il solo vocabolario.

### Misure

| Prova | Risultato |
| --- | --- |
| 92 frasi con uno o più refusi | **81 corrette per intero da sole, 7 con un clic** |
| 48 frasi giuste scritte per la prova | nessuna rovinata |
| 1.000 refusi casuali nelle richieste del progetto, per lo più brevi | **818 corretti da soli, 142 con un clic**, 33 lasciati, 7 scambiati per un'altra parola |
| Gli stessi, con il solo vocabolario | 418 da soli, 453 con un clic, 122 lasciati, 7 scambiati |
| 400 coppie di parole attaccate, come «nonho» | 168 separate da sole, 118 con un clic, 106 lasciate, 8 corrette male |
| 111 nomi sconosciuti al vocabolario (programmi, marche, piatti, farmaci), ognuno in due frasi | 9 sostituiti su 222; per 29 si propone un'alternativa |
| 2.111 richieste senza errori del progetto | 1 modificata, 1 con una proposta |
| 66 frasi in minuscolo scritte apposta, molte con nomi ambigui | 63 con tutte le maiuscole giuste; 47 senza il modello |
| 21 frasi già giuste con le stesse parole in senso comune | nessuna rovinata |
| 1.703 richieste, per lo più scritte da persone | 1 maiuscola sbagliata fra le 22 decise dal modello |

Le soglie sono state scelte su altri 700 refusi e 165 nomi: i 1.000 refusi e i 111 nomi della tabella sono serviti solo per la verifica. Correggendo sempre, senza chiedere, i refusi scambiati per un'altra parola erano 46 su 1.000 e i nomi sostituiti 69 su 222.

Fra 179 richieste con una parola dubbia, con il catalogo di prova il modello consigliato è lo stesso della frase giusta in 177. Se anche l'analisi leggesse la parola com'è scritta sarebbero 158.

**Che cosa sbaglia ancora.** Due parole esistenti e comuni (`balcone di cassa`, `miagola di note`), nomi e verbi nuovi a una lettera da una parola comune (`lootare` → `lottare`), forme verbali irregolari poco usate, testi in altre lingue. Un nome che si vuole proteggere si aggiunge a `newer` in `capitals.json`.

## 4. Miglioramento del prompt

### Con il modello remoto

```mermaid
flowchart LR
    R[Richiesta] --> S{C'è materiale<br/>incollato?}
    S -->|richiesta| M[Istruzioni<br/>ed esempi]
    S -->|solo l'inizio| M
    M --> Q[Qwen 3.8 27B]
    Q -->|limite, errore o<br/>risposta scartata| G1[GPT-OSS 120B]
    G1 -->|idem| G2[GPT-OSS 20B]
    G2 -->|idem| L[Prompt di riserva]
    Q & G1 & G2 --> C[Controlli]
    C --> P[Prompt, correzioni<br/>e campi da compilare]
```

1. **Che cosa parte** (`domain/rewriting.py`): la richiesta fino a 2.000 caratteri, con le istruzioni di `resources/writer.json` e cinque esempi. Codice e testi lunghi incollati si riconoscono e si tengono da parte: il modello ne vede i primi 600 caratteri e l'originale si riattacca identico in fondo. In tutto circa 1.700 token per richiesta.
2. **Che cosa torna** (`providers/groq.py`): un JSON con due testi, la richiesta corretta parola per parola e il prompt. Il formato è [garantito dal servizio](https://console.groq.com/docs/structured-outputs). Il ragionamento è spento per Qwen e minimo per GPT-OSS: qui serve scrivere, non riflettere.
3. **I controlli**: si scarta una risposta in un'altra lingua, che parla d'altro, che risponde alla richiesta o che contiene solo domande. Numeri, indirizzi, citazioni e nomi persi si rimettono in fondo. Titoli e grassetti si tolgono, il codice resta identico.
4. **Che cosa si mostra** (`domain/comparison.py`): le correzioni si ricavano confrontando la richiesta prima e dopo, e si elencano quelle che si possono annullare. Gli spazi come `[nome del locale]` diventano campi.
5. **Una richiesta, una scrittura** (`services/writing.py`): le ultime 50 bozze restano in memoria. Campi, annullamenti e priorità lavorano sulla bozza, senza altre chiamate; un prompt già scritto e poi ritoccato non viene riscritto (nella risposta `improvement.finished` è vero). La pagina chiede una scrittura nuova solo con il pulsante: le regole sono in `frontend/src/state/shown.js`.

**La catena.** Il piano gratuito concede a ogni modello [10 richieste al minuto, 100 al giorno e 8.000 token al minuto](https://console.groq.com/docs/rate-limits). Un modello che le ha finite riposa per il tempo indicato da `Retry-After` e intanto scrive il successivo; un modello ritirato riposa un'ora, uno che non risponde 20 secondi, e con una chiave rifiutata si fermano tutti per 10 minuti. Dopo una risposta inutilizzabile il modello riposa 10 minuti soltanto per quella richiesta. Mentre riposano tutti non parte nessuna richiesta. In tutto si aspettano al massimo 18 secondi.

**Perché in questo ordine.** Qwen 3.8 27B è di agosto 2026, GPT-OSS di un anno prima. Nelle stesse prove di Artificial Analysis il più piccolo stacca il più grande: 1.431 contro 621 nei lavori reali ([GDPval-AA](https://artificialanalysis.ai/models/qwen3-8-27b)), 48% contro 13% nell'uso di strumenti ([𝜏³-Banking](https://artificialanalysis.ai/models/gpt-oss-120b)). Quei punteggi sono con il ragionamento acceso. Su Groq è ancora in anteprima e può essere ritirato con poco preavviso: per questo ci sono gli altri due, e l'elenco si cambia con `GROQ_MODELS`.

**Quanto funziona.** Le istruzioni sono state provate su 12 richieste con un modello aperto più debole di Qwen 3.8 27B (Nemotron 3.5 Super VL): in 11 casi il prompt era utilizzabile, con refusi e maiuscole corretti; «fallo meglio» ha prodotto solo domande, e il programma le scarta. Con i modelli di Groq non c'è ancora una misura.

Lo stesso adapter funziona con altri servizi compatibili con l'API di OpenAI che accettano uno schema JSON: basta cambiare `GROQ_BASE_URL`, `GROQ_MODELS` e la chiave.

### Perché non un modello generativo locale

Ne abbiamo provati alcuni con llama.cpp su 52 frasi con refusi e 18 giuste:

| Chi corregge | Corrette su 52 | Giuste rovinate su 18 | Memoria in uso |
| --- | ---: | ---: | ---: |
| Gemma 3 270M (8 bit), riscrive la frase | 4 | 14 | 390 MB |
| Gemma 3 270M, solo le modifiche plausibili, con un vocabolario | 32 | 0 | 390 MB |
| Qwen3 0.6B (4 bit), solo le modifiche plausibili, con un vocabolario | 34 | 0 | 390 MB |
| **Vocabolario e modello bidirezionale** | **50**, 3 con un clic | **0** | **110 MB**, compreso il modello che legge i prompt |

**Scrivere il prompt** è ancora più difficile per modelli così piccoli. Su 10 richieste, con istruzioni ed esempi, Gemma 3 270M ha **risposto** invece di scrivere il prompt 9 volte (una carbonara con farina di riso e burro di arachidi); Qwen3 0.6B ha quasi sempre ricopiato la richiesta, a volte con errori nuovi. Un modello capace di farlo bene, come Qwen 3.8 27B, occupa circa 15 GB anche compresso a 4 bit: per un Raspberry Pi o un piccolo server ha senso solo da remoto.

### Il prompt di riserva

Il tuo testo resta all'inizio. Sotto si aggiungono, nell'ordine:

1. i dettagli compilati nella pagina e il materiale da incollare, per esempio `Codice: [incolla qui il codice]`;
2. per i **63 risultati noti**: ruolo, struttura e regole da `deliverables.json`;
3. per un **prompt da riutilizzare** («crea un prompt per…»): istruzioni per scrivere solo il prompt, con segnaposto come `[argomento]`;
4. per le altre richieste: alcuni requisiti del tipo di lavoro da `improvements.json`;
5. domande da porre prima di iniziare, o scelte che l'assistente può fare da solo.

Non aggiunge nulla se il testo ha già sezioni come `Requisiti:` o `Struttura:`, se è un prompt già migliorato, se è un semplice calcolo o se è troppo vago: allora propone solo i campi da completare.

## 5. Scelta del modello

```mermaid
flowchart TD
    AAI[Indici Artificial Analysis] --> T[17 competenze<br/>per ogni modello]
    ARV[Voti Arena per categoria] --> T
    A[Competenze, difficoltà<br/>e token della richiesta] --> E[Per ogni modello:<br/>abilità, token, costo, tempo]
    T --> E
    PR[Prezzi e velocità] --> E
    E --> F[Punteggio della priorità<br/>Risparmio, Bilanciato, Qualità]
    F --> V[Vincoli]
    V --> C[Classifica e motivi]
```

- **Abilità**: per ogni competenza si combinano indici e classifiche riportati alla stessa scala. 100 è il miglior modello del catalogo per quel mix.
- **Token**: risposta attesa più ragionamento tipico del modello, stimato dai tempi misurati.
- **Costo e tempo**: token per prezzi; latenza più token diviso velocità.
- **Punteggio**: abilità meno una penalità per spesa e attesa oltre un livello ragionevole per quella difficoltà. Le soglie sono in `tasks.json`.
- **Vincoli**: Risparmio non costa più di Bilanciato; Qualità non è meno capace di Bilanciato; nessun modello batte il primo consiglio su abilità, costo e tempo insieme; una sola configurazione per famiglia.
- **Immagini e video**: solo la classifica Arena pertinente, senza inventare prezzi o token.

## 6. Dati e modelli inclusi

| File in `ai_router/resources` | Che cos'è | Origine e licenza | Come si rigenera |
| --- | --- | --- | --- |
| `reader/` | Modello di embedding, 38 MB, e classificatore (`tasks.npz`) | [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small), MIT; classificatore di AI Router | `tools/build_reader.py`, `tools/train_tasks.py` |
| `speller/` | Modello per i refusi e vocabolario, 84 MB | [mmBERT-small](https://huggingface.co/jhu-clsp/mmBERT-small), MIT; elenchi di parole da OpenSubtitles, Wikipedia e cspell | `tools/build_speller.py` |
| `arena.json` | 28 classifiche | [Arena](https://arena.ai/leaderboard), CC BY 4.0 | `tools/update_arena.py` |
| `tasks.json`, `deliverables.json`, `improvements.json` | Competenze, soglie, tipi di risultato, testi | AI Router, MIT | A mano |
| `writer.json`, `capitals.json` | Istruzioni ed esempi per il modello remoto; nomi e sigle con le loro maiuscole | AI Router, MIT | A mano |

La cartella `data/` e il volume `ai-router-data` contengono la copia privata del catalogo di Artificial Analysis: **non si possono pubblicare**.

## 7. Container

- **amd64 e arm64** con lo stesso `Dockerfile`. Pagina e librerie si preparano sul processore di chi costruisce e la fase finale copia soltanto: l'immagine ARM si crea anche da un PC, senza emulazione. La versione arm64 è stata provata in emulazione, con gli stessi risultati; i tempi su una scheda reale non sono stati misurati.
- Le librerie sono quelle esatte di `requirements.lock`, senza le parti che servono solo a scaricare o convertire modelli: 130 MB invece di 227.
- Utente non root, disco in sola lettura, nessun privilegio, limiti di 2 processori e 512 MB. Le chiavi arrivano da `.env` come variabili d'ambiente e **non sono nell'immagine**.
- I due modelli si caricano all'apertura della pagina e si tolgono dopo `MODEL_IDLE_MINUTES`: da circa 160 MB si torna a 75.
- I log sono JSON e non contengono prompt, chiavi o intestazioni. La telemetria di ONNX Runtime è disattivata.

## 8. Quando qualcosa non risponde

- **Groq**: 10 secondi per modello e 18 in tutto, poi il prompt di riserva (sezione 4).
- **Artificial Analysis**: 20 secondi per pagina; nuova prova dopo 15 secondi per problemi di rete, 60 per errori del servizio, 600 per gli altri; con troppe richieste si rispetta `Retry-After`. Nel frattempo resta valido l'ultimo catalogo. Al primo avvio, quando non ce n'è ancora uno, si aspetta un secondo: poi il prompt arriva da solo, con l'errore `starting`, e la pagina aggiunge il consiglio appena i dati ci sono.
- **Arena**: 40 secondi per pagina, 4 tentativi con pause crescenti; se falliscono resta la copia che c'è e si riprova dopo 6 ore.
- **Modello dei refusi**: se manca o si rompe, restano le correzioni in cui il vocabolario non ha dubbi, le altre si propongono e il consiglio arriva lo stesso.
- **Pagina**: una nuova richiesta annulla la precedente; dopo 90 secondi appare un errore leggibile.

## 9. Pubblicare su GitHub

1. **Non pubblicare** `.env` e `data/`. Il `.gitignore` li esclude se usi Git o GitHub Desktop.
2. Il caricamento dal sito, trascinando i file, non applica `.gitignore` e accetta [al massimo 25 MiB per file](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository): due file di `speller/` (45 e 31 MB) lo superano. Con Git o GitHub Desktop il limite è 100 MiB e non serve Git LFS.
3. Prima del primo push attiva la [protezione dei segreti](https://docs.github.com/en/code-security/getting-started/secret-scanning). Se una chiave finisce in un commit, **revocala**: cancellare il file dopo non basta.
4. Se riusi un ramo esistente, elimina prima i vecchi file.
5. Mantieni le attribuzioni del [README](../README.md#dati-e-licenze).

### Pubblicare una versione nuova

1. Scrivi il numero nuovo in `frontend/package.json` e `frontend/package-lock.json` e le novità in [CHANGELOG.md](../CHANGELOG.md).
2. Registra e numera le modifiche, per esempio per la 2.1.0:

   ```sh
   git add -A
   git commit -m "Versione 2.1.0"
   git tag -a v2.1.0 -m "AI Router 2.1.0"
   git push origin main v2.1.0
   ```
3. Su GitHub apri **Releases → Draft a new release**, scegli il tag e pubblica.

## 10. Dove intervenire

| Vuoi cambiare | File |
| --- | --- |
| **Come scrive il modello remoto** | `ai_router/resources/writer.json` |
| Quali modelli e in che ordine | `GROQ_MODELS` in `.env` |
| Che cosa si accetta dal modello remoto | `ai_router/domain/rewriting.py` |
| Nomi e sigle con la maiuscola | `ai_router/resources/capitals.json` |
| Quando un refuso si corregge, si propone o si lascia stare | `ai_router/domain/certainty.py` |
| Quanto pesano frequenza e tipo di errore; quanto deve convincere una maiuscola | `ai_router/domain/doubts.py`, `ai_router/domain/capitals.py` |
| Abbreviazioni ed errori fissi | `ai_router/domain/text.py` |
| Nomi, ruoli, strutture e campi dei risultati | `ai_router/resources/deliverables.json` |
| Requisiti per richieste generiche | `ai_router/resources/improvements.json` |
| Competenze, soglie, spesa e attesa | `ai_router/resources/tasks.json` |
| Riconoscimento del compito | `tools/examples.json`, poi `python tools/train_tasks.py` |
| Formula di scelta | `ai_router/domain/routing_policy.py` |
