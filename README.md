# AI Router

Scrivi che cosa vuoi ottenere: AI Router corregge refusi e maiuscole, scrive un **prompt da copiare** e consiglia **il modello per quel compito**. Per i modelli di testo stima:

- **abilità** nel tipo di lavoro richiesto
- **token** che genererà, ragionamento compreso
- **costo** e **tempo** della richiesta

Il programma **non esegue il prompt**. Il consiglio si calcola sul tuo computer, con i dati di [Artificial Analysis](https://artificialanalysis.ai/) (indici, prezzi, velocità) e le classifiche di [Arena](https://arena.ai/leaderboard) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Il prompt migliorato lo scrive un modello linguistico su [Groq](https://groq.com/): serve una chiave gratuita e **il testo della richiesta viene inviato a Groq**. Senza chiave lo compone il programma da solo, con testi già pronti, e nulla esce dal computer.

## Avvio con Docker Compose

Serve solo Docker 23 o successivo, con il comando `docker compose`. Scarica il progetto con Git, oppure da **Code → Download ZIP**, e avvialo dalla sua cartella:

```sh
git clone https://github.com/loremanno12/ai-router.git
cd ai-router
docker compose up --build -d
docker compose ps
```

Quando il servizio è `healthy` apri **http://localhost:7860**. Lo stesso comando aggiorna il programma dopo una modifica. Per i log usa `docker compose logs --tail 100 ai-router`, per fermarlo `docker compose down` (senza `-v`, che cancellerebbe la cache).

L'avvio è manuale: il container non apre il browser e non riparte da solo dopo un riavvio del computer. Se lo vuoi sempre attivo cambia `restart` in `unless-stopped` nel file `compose.yaml`.

### Le chiavi

Sono due, gratuite e indipendenti. Se non hai già un file `.env`, crealo copiando `.env.example`; scrivi le chiavi e poi esegui `docker compose up -d`.

| Nel file `.env` | A che cosa serve | Dove si crea | Senza |
| --- | --- | --- | --- |
| `ARTIFICIAL_ANALYSIS_API_KEY` | Prezzi e abilità dei modelli | [artificialanalysis.ai/data-api](https://artificialanalysis.ai/data-api) | Niente consiglio per i testi; restano prompt, immagini e video |
| `GROQ_API_KEY` | Far scrivere il prompt a un modello linguistico | [console.groq.com/keys](https://console.groq.com/keys) | Il prompt lo compone il programma |

Il file `.env` è escluso da git e dall'immagine: non pubblicarlo. Il catalogo di Artificial Analysis si aggiorna ogni 24 ore, non a ogni prompt, così si resta entro le 100 richieste gratuite al giorno. Le 28 classifiche di Arena sono incluse e si aggiornano ogni 7 giorni senza chiave.

Per provarlo con modelli e prezzi inventati, senza chiave, imposta `AI_ROUTER_DEMO=true`.

### Su Linux ARM

L'immagine è la stessa per **amd64** e **arm64**: Raspberry Pi 4 e 5 con sistema operativo **a 64 bit**, server Ampere e AWS Graviton, Mac con Apple Silicon. Sul dispositivo si usa lo stesso `docker compose up --build -d`. I sistemi a 32 bit non sono supportati. Su Raspberry Pi OS installa Docker [dal suo repository](https://docs.docker.com/engine/install/debian/): il pacchetto `docker.io` può essere troppo vecchio.

Per non compilare sul dispositivo puoi preparare l'immagine su un PC e copiarla:

```sh
docker buildx build --platform linux/arm64 -t ai-router:local --load .
docker save ai-router:local | ssh utente@raspberry docker load
```

Sul dispositivo bastano allora `compose.yaml`, `.env` e il comando `docker compose up -d --no-build`.

- La pagina risponde solo sul dispositivo stesso. Per aprirla dal tuo PC senza esporla usa `ssh -L 7860:127.0.0.1:7860 utente@raspberry`; per aprirla a tutta la rete di casa imposta in `.env` sia `BIND_ADDRESS=0.0.0.0` sia un `AI_ROUTER_TOKEN`.
- Con un solo core imposta `CPU_THREADS=1`.
- Su Raspberry Pi OS Docker può avvisare che i limiti di memoria non sono attivi: il programma funziona lo stesso.

## Come funziona

La spiegazione completa, con diagrammi, misure e limiti, è in [Come funziona AI Router](docs/COME_FUNZIONA.md).

**Il modello da consigliare non lo sceglie un LLM**, ma una formula: stessi dati e stessa richiesta danno sempre lo stesso risultato. Due piccoli modelli locali leggono il testo: uno riconosce il tipo di lavoro, l'altro sceglie la parola giusta quando trova un refuso. Si caricano quando apri la pagina e si tolgono dalla memoria dopo 5 minuti senza richieste. Il modello su Groq scrive soltanto il prompt e non occupa memoria qui.

| Memoria del container (amd64) | |
| --- | ---: |
| Appena avviato | circa 50 MB |
| Mentre lo usi | circa 160 MB |
| Dopo 5 minuti senza richieste | circa 75 MB |

### Il prompt migliorato

Con la chiave di Groq, quando premi **Consiglia** il consiglio appare subito e il prompt poco dopo, appena il modello lo ha scritto. Se poi cambi il testo il consiglio si aggiorna da solo, mentre il prompt si riscrive solo quando premi di nuovo **Consiglia**: così le richieste gratuite durano di più. Il modello corregge la richiesta e aggiunge ciò che specificherebbe un esperto di quel lavoro: parti, destinatari, tono, limiti, formato. Non deve rispondere né inventare: per i dati che conosci solo tu lascia uno spazio come `[nome del locale]`, che nella pagina diventa un **campo da compilare**.

| Richiesta | Che cosa ottieni |
| --- | --- |
| «crea un sitoweb per il mio ristorrante a milano» | La richiesta corretta, con pagine, contenuti e formato di consegna, e un campo per il nome del locale |
| «crea un **report di ricerca**» | Un prompt che chiede il report: argomento, struttura, fonti, lunghezza |
| «crea un **prompt per** un report di ricerca» | Un prompt che chiede **un altro prompt riutilizzabile**, non il report |

- **Tre modelli, uno dopo l'altro**: Qwen 3.8 27B, GPT-OSS 120B e GPT-OSS 20B. Il piano gratuito di Groq concede a ciascuno [10 richieste al minuto e 100 al giorno](https://console.groq.com/docs/rate-limits); quando uno le finisce tocca al successivo. Poi la pagina avvisa e il prompt lo compone il programma. L'elenco si cambia con `GROQ_MODELS`.
- **Una richiesta si scrive una volta sola**: compilare un campo, annullare una correzione o cambiare priorità non consuma altre richieste.
- **Codice e testi lunghi incollati** sotto la richiesta non vengono riscritti: a Groq arriva solo l'inizio (600 caratteri) e l'originale si riattacca identico. Oltre i 2.000 caratteri la richiesta non viene riscritta, e la pagina lo dice: riassumerla farebbe perdere dettagli.
- Se la risposta è in un'altra lingua, parla d'altro o risponde alla domanda invece di scrivere il prompt, il programma la scarta. Se perde numeri, nomi o indirizzi, li rimette. Se nessun modello ne dà una utilizzabile, quella stessa richiesta non riparte per 10 minuti: premere di nuovo consumerebbe soltanto altre richieste.

### Refusi e maiuscole

Le correzioni si vedono nella pagina e si annullano con un clic. Quando il modello su Groq non è disponibile ci pensa il correttore locale: parole che non esistono, accenti, doppie, apostrofi, scambi che si capiscono solo dalla frase, come «il computer **e** lento» → «**è**», e maiuscole di nomi, marchi e sigle. Per le parole ambigue decide la frase: «un vestito rosa per **Rosa**». Non tocca codice, indirizzi, citazioni e il materiale incollato.

**Se non è sicuro, chiede.** Una parola sconosciuta può essere un refuso o un nome: quando ha un dubbio il correttore la lascia com'è e la mostra in **Da controllare** con una o due alternative, per esempio «mtuo: mutuo? muto?». Un clic la corregge, altrimenti resta come l'hai scritta. Il modello consigliato tiene già conto dell'alternativa più probabile.

### Il modello consigliato

1. **Identifica il lavoro**: risultato, argomento, difficoltà, lunghezza e competenze necessarie. Se la richiesta è vaga lo segnala.
2. **Valuta ogni modello su 17 competenze**, unendo gli indici di Artificial Analysis e le classifiche di Arena, e le pesa in base al lavoro. Il punteggio è relativo al catalogo: 100 è il modello migliore per quel compito, non una percentuale di risposte corrette.
3. **Stima token, costo e attesa** per il prompt che copieresti davvero.
4. **Sceglie senza casualità** in base alla priorità. **Risparmio** non costa più di **Bilanciato**; **Qualità** non è meno capace di Bilanciato; nessun altro modello batte il consiglio su abilità, prezzo e tempo insieme.

Per **immagini e video** confronta i generatori nella classifica Arena pertinente e non inventa token o prezzi; nelle impostazioni si possono scegliere anche i fornitori che fanno solo quelli. Su computer la **mappa dei modelli** li mostra tutti: più in alto sono più capaci, più a sinistra costano meno.

### Quanto sono affidabili le stime

- **Correttore locale, refusi**: di 1.000 refusi casuali ne corregge 818 da solo e 142 con un clic; 33 restano e 7 diventano un'altra parola. Su 2.111 richieste senza errori ne cambia una. Un nome che non conosce resta com'è scritto 96 volte su 100.
- **Correttore locale, maiuscole**: 63 frasi giuste su 66 scritte apposta con nomi ambigui, nessuna rovinata su 21 già giuste. Su 1.703 richieste, per lo più scritte da persone, ne ha messa fuori posto una.
- **Tipo di lavoro**: giusto nel 91% di 76 richieste di tutti i giorni e nel 65% di 1.309 richieste vere, molto più disordinate; tra le prime due ipotesi c'è quella giusta l'81% delle volte. Conosce solo italiano e inglese.
- **Difficoltà**: a non più di un gradino, su cinque, dal voto dato a mano nell'87% dei casi.
- **Lunghezza della risposta**: tra la metà e il doppio di quella vera nel 70% dei casi.
- **Token di ragionamento, costi e tempi sono ordini di grandezza**, non preventivi.

## Personalizzazione

| File | Che cosa puoi cambiare |
| --- | --- |
| `.env` | Chiavi, modelli di Groq, porta, accesso dalla rete, minuti prima di liberare la memoria, intervalli di aggiornamento: vedi `.env.example` |
| `ai_router/resources/writer.json` | Istruzioni ed esempi per il modello che scrive il prompt: è il file che conta di più per la qualità |
| `ai_router/resources/capitals.json` | Nomi, marchi e sigle con le loro maiuscole |
| `ai_router/resources/tasks.json` | Competenze e loro fonti, pesi per tipo di lavoro, soglie, spesa e attesa per ogni priorità |
| `ai_router/resources/deliverables.json` | I 63 tipi di risultato riconosciuti, in italiano e inglese, e i testi del prompt composto senza Groq |
| `ai_router/resources/improvements.json` | Lo stesso per le richieste generiche |
| `tools/examples.json` | Richieste d'esempio per ogni tipo di lavoro e difficoltà. Dopo averle cambiate esegui `python tools/train_tasks.py` |
| `frontend/src/index.css` | Colori e arrotondamenti |

## Il codice e i test

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check ai_router tests tools
cd frontend
npm ci
npm test
npm run lint
npm run build
```

I test usano dati inventati e non richiedono chiavi né rete; per provare la pagina con un finto Groq c'è `python tests/mock_groq.py`. Per avviare il programma senza Docker servono Python 3.10 o successivo, le dipendenze di `requirements.txt` e la pagina compilata: poi `python -m ai_router.main`, con `--demo` per la prova. Le versioni esatte usate nel container sono in `requirements.lock`.

Le novità di ogni versione sono in [CHANGELOG.md](CHANGELOG.md).

## Dati e licenze

Il programma è distribuito con **licenza MIT** (file [LICENSE](LICENSE)). Usa materiale di altri:

- **Artificial Analysis**: la pagina cita sempre la fonte, è una condizione d'uso e non va tolta. I dati grezzi non si possono ridistribuire: per questo `data/` e il volume `ai-router-data` non vanno pubblicati. La chiave gratuita è per uso personale o interno; per offrire AI Router ad altri, per esempio come sito pubblico, i [termini](https://artificialanalysiscdn.com/legal/ProDataPlatformTerms.pdf) richiedono il consenso scritto (punto 2.5). AI Router non è affiliato ad Artificial Analysis.
- **Groq**: la chiave gratuita vale per il tuo account, con il [contratto di Groq](https://console.groq.com/docs/legal/services-agreement). Groq dichiara di [non conservare i testi](https://console.groq.com/docs/your-data) salvo guasti o abusi, al massimo per 30 giorni e negli Stati Uniti, e di non usarli per l'addestramento; la conservazione si può disattivare del tutto dalle impostazioni dell'account. AI Router non è affiliato a Groq.
- **Arena**: le [classifiche](https://arena.ai/leaderboard) vengono dal [dataset ufficiale](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset), licenza [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Abilità combinate, stime e consigli sono elaborazioni di AI Router.
- **Il modello che legge i prompt** deriva da multilingual-e5-small di Microsoft, licenza MIT: [dettagli](ai_router/resources/reader/README.md).
- **Il modello dei refusi** deriva da mmBERT-small della Johns Hopkins University; il **vocabolario** da elenchi di parole ricavati da OpenSubtitles, Wikipedia e cspell. Gli autori li distribuiscono con licenza MIT: [dettagli](ai_router/resources/speller/README.md).
- **L'addestramento** ha usato le richieste di [arena-human-preference-140k](https://huggingface.co/datasets/lmarena-ai/arena-human-preference-140k), licenza CC BY 4.0. Nel progetto ci sono solo i numeri ricavati, non i testi.

## Sicurezza

Il servizio è raggiungibile solo dal computer su cui gira, non usa l'utente root e ha il disco in sola lettura, tranne la cache. Con **`AI_ROUTER_TOKEN`** la pagina chiede un codice di accesso e lo tiene in memoria solo fino alla ricarica; i client API lo inviano in `X-AI-Router-Token` e la documentazione delle API si spegne. È un codice condiviso, non un sistema multiutente: per esporre il servizio a Internet servono anche HTTPS e limiti di traffico. I log non contengono prompt, codici, chiavi o intestazioni. Il testo delle richieste resta in memoria solo per non riscrivere due volte lo stesso prompt. Non pubblicare l'uscita di `docker compose config`: contiene le chiavi.
