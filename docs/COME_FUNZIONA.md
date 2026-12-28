# Come funziona AI Router

AI Router aiuta a preparare una richiesta per un assistente AI e a scegliere il modello con cui usarla. **Non esegue il prompt, non lo invia a un LLM e non usa un modello generativo per riscriverlo.** Tutto il lavoro sul testo avviene nel processo locale (o nel container Docker); verso l'esterno partono soltanto le richieste per scaricare i dati pubblici sui modelli.

| Domanda | Risposta breve |
| --- | --- |
| Usa un LLM? | No. Né per correggere, né per migliorare il prompt, né per scegliere il modello. |
| Usa un modello di machine learning? | Sì: un **modello di embedding** locale (encoder) e un **classificatore lineare** addestrato per questo progetto. Non generano testo. |
| Come nasce il prompt migliorato? | Da regole e testi scritti a mano in `ai_router/deliverables.json` e `ai_router/improvements.json`, scelti in base al risultato e al tipo di lavoro riconosciuti. |
| Come viene scelto il modello? | Con una formula deterministica: abilità nelle competenze richieste, costo e tempo stimati, priorità scelta. Stessi dati e stessa richiesta danno sempre lo stesso risultato. |
| Che cosa esce dal computer? | Solo il download del catalogo di [Artificial Analysis](https://artificialanalysis.ai/) (con la chiave, di norma una volta al giorno) e delle classifiche di [Arena](https://arena.ai/leaderboard) (senza chiave, di norma una volta alla settimana). Il prompt resta locale. |

## 1. Componenti

```mermaid
flowchart LR
    U[Browser<br/>React + Vite] -->|POST /api/advise<br/>JSON| W[web<br/>FastAPI]
    W --> S[services<br/>AdviceService]
    S --> P[PromptService<br/>testo, risultato,<br/>analisi, prompt]
    S --> R[RecommendationService<br/>abilità, costi, scelta]
    P --> D[(domain<br/>regole e formule)]
    R --> D
    P --> M[providers/local_model<br/>encoder ONNX locale]
    R --> AA[providers/artificial_analysis<br/>catalogo + cache]
    R --> AR[providers/arena<br/>snapshot + aggiornamenti]
    AA -->|HTTPS, chiave| AAE[(Artificial Analysis API)]
    AR -->|HTTPS| HF[(Dataset Arena<br/>Hugging Face)]
    AA --- V[(volume /app/data)]
    AR --- V
```

| Cartella | Responsabilità | Può usare |
| --- | --- | --- |
| `ai_router/web` | Route HTTP, validazione, errori, pagina statica | `services` |
| `ai_router/services` | Orchestrazione di una richiesta, cache della tabella delle abilità, metriche | `domain`, contratti in `services/ports.py` |
| `ai_router/domain` | Regole: testo, risultato richiesto, analisi, prompt, abilità, formula di scelta | solo `core` e file JSON inclusi |
| `ai_router/providers` | Adapter concreti: encoder ONNX, Artificial Analysis, Arena, dati demo | `domain`, `core` |
| `ai_router/core` | Configurazione, percorsi, log JSON, scrittura atomica della cache | libreria standard e `python-dotenv` |
| `frontend/src` | Interfaccia: stato della pagina, richieste annullabili, presentazione | API JSON |

Le regole tra livelli sono verificate da `tests/test_architecture.py`.

## 2. Percorso di una richiesta

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant P as PromptService
    participant E as Encoder locale
    participant R as RecommendationService
    B->>A: prompt, priorità, fornitori, campi
    A->>P: prepare()
    P->>P: 1. pulizia e lingua (regole)
    P->>P: 2. risultato richiesto e refusi del nome (grammatica)
    P->>E: 3. testo → 768 numeri
    E-->>P: vettore
    P->>P: 4. compito, difficoltà, lunghezza (classificatore lineare)
    P->>P: 5. prompt migliorato (modelli di testo JSON)
    A->>R: 6. abilità, token, costo, tempo e scelta
    R-->>A: classifica e motivi
    A-->>B: un solo documento JSON
```

1. **Pulizia** (`domain/text.py`): ripara la codifica, gli spazi e un elenco chiuso di errori comuni. Riconosce italiano o inglese contando parole frequenti.
2. **Risultato richiesto** (`domain/deliverables.py`, `domain/grammar.py`): cerca il verbo di creazione e il nome del risultato tra i **63 tipi** e **1.079 nomi** di `deliverables.json`. Distingue, per esempio, «crea un report» da «crea un prompt per un report».
3. **Embedding** (`providers/local_model.py`): l'encoder trasforma la richiesta in 768 numeri: 384 dall'ultimo strato e 384 da uno intermedio. Testi simili danno numeri vicini, anche con qualche refuso.
4. **Analisi** (`domain/analysis.py`, `domain/features.py`): un classificatore lineare combina **768 numeri + 69 indizi testuali + 9 misure** e produce le probabilità di **57 varianti** di **16 compiti**, la difficoltà e la lunghezza probabile della risposta. Se la richiesta nomina un risultato noto, valgono soprattutto i valori tipici di quel risultato.
5. **Prompt migliorato** (`domain/improver.py`, `domain/prompt_fields.py`, `domain/prompt_sections.py`): conserva il testo e aggiunge in fondo le parti mancanti.
6. **Scelta del modello** (`domain/skills.py`, `domain/routing_policy.py`): confronta tutti i modelli del catalogo con la stessa formula.

## 3. Correzione dei refusi: che cosa fa davvero

La correzione è **volutamente conservativa**: non è un correttore ortografico completo. Applica solo modifiche considerate sicure, per non cambiare il significato del testo.

| Fase | Che cosa corregge | Esempio | Che cosa non fa |
| --- | --- | --- | --- |
| Codifica e spazi | Caratteri rovinati, spazi doppi, punteggiatura ripetuta | `perchÃ©` → `perché` | — |
| Elenco fisso | **25** errori italiani e **14** inglesi | `xke` → `perché`, `nn` → `non`, `e'` → `è`, `teh` → `the` | Non riconosce errori fuori elenco |
| Nome del risultato | Una lettera sbagliata, mancante, in più o scambiata nel **verbo iniziale** o nel **nome del risultato**. Le parole devono avere almeno 4 lettere e non essere già note al vocabolario dell'encoder. Massimo due correzioni. | `reporti` → `report`, `mial` → `mail`, `scirvi` → `scrivi`, `piano di allenamendo` → `piano di allenamento` | Si attiva solo se non trova alcun risultato (o, per un meta-prompt, che cosa deve creare) oppure se il refuso nasconde un risultato più preciso |
| Prima parola | Maiuscola iniziale, se la parola è comune | `crea` → `Crea` | — |

Codice, indirizzi, percorsi e testo tra virgolette restano invariati. Se la richiesta parla di ortografia («correggi gli errori…») il testo non viene toccato, per non nascondere proprio gli errori da correggere.

### Limiti misurati

Su 18 frasi di prova con refusi, **6 restano uguali**, a parte la maiuscola. Gli errori su parole qualsiasi non vengono corretti, per esempio `semplicie`, `ingelse`, `compleano`, `pyton`, `corregere`, `ristorrante`, `inteligenza`.

Per la scelta del compito l'encoder tollera bene questi refusi: `pyton` resta un lavoro di programmazione. Contano molto di più gli errori nel **nome del risultato**, che decide modello di prompt, campi, competenze e quindi anche il modello consigliato. Dalla versione attuale vengono corretti anche quelli di 4 lettere e quelli che prima lasciavano un risultato più generico:

| Scritto | Prima | Ora | Che cosa cambia |
| --- | --- | --- | --- |
| `scrivi una mial al mio capo` | scrittura generica | email | Struttura per email invece di 3 requisiti generici |
| `vorrei un piano di allenamendo` | piano di lavoro | piano di allenamento | Campi su obiettivo, livello e tempo invece di squadra e budget |
| `write a reserch report` | report generico | research report | Struttura di ricerca e, nella prova demo, un altro modello consigliato |

Prima di applicarla, la modifica è stata confrontata su 1.842 richieste locali: sono cambiate 5 letture, quattro previste e una (`codes` → `code` in una richiesta di sito web) coerente con la richiesta. Correggere tutte le parole richiederebbe invece un dizionario italiano e inglese con frequenze: aumenterebbe la copertura, ma con il rischio di modificare parole giuste e con licenze da valutare.

## 4. Miglioramento del prompt

Il testo originale resta all'inizio. AI Router aggiunge, nell'ordine:

1. dettagli compilati nella pagina e materiale da incollare, per esempio `Codice: [incolla qui il codice]`;
2. per i **63 risultati noti**: ruolo, struttura e regole da `deliverables.json`;
3. per un **prompt da riutilizzare** («crea un prompt per…»): istruzioni per scrivere solo il prompt, con segnaposto come `[argomento]`;
4. per le altre richieste: alcuni requisiti del tipo di lavoro da `improvements.json` (di più se il compito è difficile);
5. domande da porre prima di iniziare, oppure scelte che l'assistente può fare da solo.

In alcuni casi **non aggiunge nulla**:

- il testo ha già sezioni proprie come `Requisiti:`, `Regole:`, `Vincoli:` o `Struttura:`;
- il testo è un prompt già migliorato da AI Router, riconosciuto riga per riga;
- è un semplice calcolo («quanto fa 12 per 4»);
- la richiesta è troppo vaga: allora propone solo i campi da completare.

## 5. Scelta del modello

```mermaid
flowchart TD
    AAI[Indici Artificial Analysis] --> T[Tabella: 17 competenze<br/>per ogni modello]
    ARV[Voti Arena per categoria] --> T
    A[Analisi della richiesta<br/>competenze, difficoltà, token] --> E[Per ogni modello:<br/>abilità, token, costo, tempo]
    T --> E
    PR[Prezzi e velocità<br/>Artificial Analysis] --> E
    E --> F[Punteggio della priorità<br/>Risparmio, Bilanciato, Qualità]
    F --> V[Vincoli: soglia di abilità,<br/>nessun modello migliore su tutto,<br/>un livello per famiglia]
    V --> C[Classifica e motivi]
```

- **Abilità**: per ogni competenza (scrittura, codice, fatti, legge, medicina…) si combinano indici di Artificial Analysis e classifiche di Arena riportati alla stessa scala. Il risultato è normalizzato: 100 = miglior modello del catalogo per quel mix di competenze.
- **Token**: risposta attesa più ragionamento tipico del modello, stimato dai tempi misurati da Artificial Analysis e aumentato con la difficoltà.
- **Costo e tempo**: token in ingresso e in uscita moltiplicati per i prezzi; latenza più token diviso velocità.
- **Punteggio**: parte dall'abilità, la confronta con la soglia necessaria e penalizza spesa e attesa oltre un livello ragionevole per quella difficoltà. Le soglie per le tre priorità sono in `ai_router/tasks.json`.
- **Vincoli**: Risparmio non costa più di Bilanciato; Qualità non è meno capace di Bilanciato; il primo consiglio non può essere superato su abilità, costo e tempo contemporaneamente.
- **Immagini e video**: si usa solo la classifica Arena pertinente, senza inventare prezzi o token.

I risultati cambiano quando cambiano i dati: catalogo ogni 24 ore, classifiche ogni 7 giorni.

## 6. Modelli e dati inclusi

| File | Che cos'è | Origine e licenza | Come si rigenera |
| --- | --- | --- | --- |
| `ai_router/model/model.onnx`, `layers.bin`, `words.bin`, `tokenizer.json` | Encoder di embedding (circa 38 MB, 8 bit, vocabolario Unigram di 32.000 pezzi) | Ridotto da [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small), licenza MIT | `python tools/build_model.py` |
| `ai_router/model/tasks.npz` | Classificatore lineare: 846 ingressi, 59 uscite | AI Router, MIT; addestrato con 2.163 esempi, 112 voti di difficoltà e numeri derivati da richieste reali | `python tools/train_tasks.py` |
| `tools/real_requests.npz` | Solo numeri derivati da 1.309 richieste etichettate (nessun testo) | [arena-human-preference-140k](https://huggingface.co/datasets/lmarena-ai/arena-human-preference-140k), CC BY 4.0 | Fuori dal repository |
| `ai_router/arena.json` | Snapshot di 28 classifiche | [Arena](https://arena.ai/leaderboard), CC BY 4.0 | `python tools/update_arena.py` |
| `ai_router/tasks.json`, `deliverables.json`, `improvements.json` | Competenze, policy, tipi di risultato e testi | AI Router, MIT | A mano |
| `data/` o volume `ai-router-data` | Cache privata del catalogo Artificial Analysis | Termini di Artificial Analysis | Automaticamente con la chiave; **non pubblicare** |

## 7. Esecuzione con Docker

```mermaid
flowchart LR
    H[Computer host<br/>127.0.0.1:7860] --> C
    subgraph C[Container ai-router]
      API[Uvicorn + FastAPI<br/>utente 10001]
      FS[root in sola lettura<br/>/tmp temporaneo]
    end
    C --- VOL[(volume ai-router-data)]
    C -->|HTTPS ogni 24 h| AAE[(Artificial Analysis)]
    C -->|HTTPS ogni 7 giorni| HF[(Arena su Hugging Face)]
```

- Build in due stadi: Node 22 compila la pagina, l'immagine finale contiene solo Python 3.12, il programma e la pagina compilata.
- Il container è raggiungibile solo dal computer locale, gira come utente non root, ha la radice in sola lettura e limiti di 2 CPU e 768 MiB.
- La chiave arriva da `.env` come variabile d'ambiente: **non è nell'immagine**.
- I log sono JSON e non contengono prompt, chiavi o intestazioni. La telemetria di ONNX Runtime è disattivata.

## 8. Pubblicare su GitHub

1. **Non pubblicare** `.env`, `data/`, `frontend/node_modules/`, `frontend/dist/`, cartelle `__pycache__` e archivi di backup. Il `.gitignore` li esclude se usi Git o GitHub Desktop.
2. Il caricamento dal sito GitHub, trascinando file o cartelle, **non applica `.gitignore`**, accetta [al massimo 100 file per volta e 25 MiB per file](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository). Il progetto ha circa 140 file: conviene GitHub Desktop, partendo dal pacchetto ripulito e non dalla cartella di lavoro.
3. Prima del primo push attiva la [protezione dei segreti](https://docs.github.com/en/code-security/getting-started/secret-scanning). Se una chiave fosse finita in un commit, **revocala e generane una nuova**: cancellare il file in un commit successivo non basta ([guida](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)).
4. Il file più grande pesa circa 24 MB, sotto i limiti di 25 MiB del sito e di 100 MiB di Git: Git LFS non è necessario.
5. Se riusi un ramo esistente, elimina prima i vecchi file: aggiungere quelli nuovi non rimuove quelli precedenti, e il ramo mescolerebbe due programmi diversi.
6. Mantieni le attribuzioni: codice MIT, modello MIT, Arena CC BY 4.0. Il piano gratuito di Artificial Analysis è per uso personale o interno: un servizio pubblico richiede il consenso scritto di Artificial Analysis.
7. Prima di pubblicare esegui i controlli indicati nel [README](../README.md#il-codice-e-i-test).

## 9. Dove intervenire

| Vuoi cambiare | File |
| --- | --- |
| Errori corretti automaticamente | `ai_router/domain/text.py` |
| Riconoscimento e correzione dei nomi dei risultati | `ai_router/domain/grammar.py`, `ai_router/domain/deliverables.py`, nomi in `ai_router/deliverables.json` |
| Ruoli, strutture, regole e campi dei risultati | `ai_router/deliverables.json` |
| Requisiti per richieste generiche | `ai_router/improvements.json` |
| Competenze, soglie, spesa e attesa | `ai_router/tasks.json` |
| Riconoscimento del compito | `tools/examples.json`, poi `python tools/train_tasks.py` |
| Formula di scelta | `ai_router/domain/routing_policy.py` |
