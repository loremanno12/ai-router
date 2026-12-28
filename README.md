# AI Router

Scrivi che cosa vuoi ottenere: AI Router prepara un **prompt da copiare** e consiglia **il modello per quel compito**. Per i modelli di testo stima:

- **abilità** nel tipo di lavoro richiesto
- **token** che genererà, ragionamento compreso
- **costo** e **tempo** della richiesta

L'analisi avviene sul tuo computer. Il programma **non esegue il prompt e non lo invia ai modelli**. Scarica solo i dati sui quali fonda i consigli: indici, prezzi e velocità da [Artificial Analysis](https://artificialanalysis.ai/), classifiche per compito da [Arena](https://arena.ai/leaderboard) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).

## Deploy manuale con Docker Compose

Serve Docker con motore Linux in esecuzione e il comando `docker compose`. Sul computer host **non** servono Python, Node, ONNX o una GPU. Dalla radice del repository:

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Apri tu **http://localhost:7860** quando il servizio è `healthy`. La verifica di salute controlla che l'API risponda, non che il catalogo esterno sia disponibile. **Nessun avvio automatico del browser o del servizio al riavvio dell'host.** Per leggere i log usa `docker compose logs --tail 100 ai-router`; per fermare e rimuovere il container usa `docker compose down`. Non aggiungere `-v` se vuoi conservare la cache.

- La prima build scarica immagini base, dipendenze Python e pacchetti npm. Le build successive riutilizzano la cache. Gli asset React sono compilati con Node 22 e copiati nell'immagine Python 3.12; Node non è installato a runtime.
- Il servizio è pubblicato **solo su loopback**. `SERVER_PORT` sceglie la porta sull'host; nel container la porta resta 7860. Il processo non è root e usa un filesystem in sola lettura, salvo la cache su volume e i temporanei. Il limite runtime è di 2 CPU e 768 MiB; non è un limite della build.
- Compose legge le impostazioni previste da `.env` nella radice; non include il file nel contesto di build. La cache dell'installazione Python resta intatta. Il **volume nominato** `ai-router-data` è separato: al primo avvio normale il catalogo viene scaricato con la tua chiave. Non pubblicare il volume o il suo contenuto.
- Le scorciatoie Windows `avvia.bat` e `avvia-demo.bat` eseguono **Compose in primo piano**, senza installare pacchetti sull'host. Per lo sviluppo locale restano `python -m ai_router.main` e `python router_main.py` (Python 3.10+, dipendenze in `requirements.txt` e pagina compilata).

### La chiave

1. Crea un account e genera una chiave API da [artificialanalysis.ai/data-api](https://artificialanalysis.ai/data-api).
2. Solo se non ne hai già una, crea `.env` partendo da `.env.example`. Imposta `ARTIFICIAL_ANALYSIS_API_KEY` nella tua copia privata.
3. Esegui `docker compose up -d` per applicare la configurazione. Non sovrascrivere una `.env` già configurata.

Il file `.env` è escluso da git: non pubblicarlo. Il catalogo di Artificial Analysis si aggiorna normalmente ogni 24 ore, non a ogni prompt: così si resta entro le 100 richieste gratuite giornaliere. Anche senza una chiave puoi migliorare il prompt e ottenere consigli per immagini e video.

Per Arena non serve una chiave. Sono incluse **28 classifiche**, con date distinte per categoria (la più recente è del 24 dicembre 2026). Per impostazione predefinita, dopo 7 giorni il programma cerca gli aggiornamenti in background nel [dataset ufficiale di Arena](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset); nel frattempo usa la copia disponibile. Imposta `ARENA_REFRESH_DAYS=0` per usare solo le classifiche già presenti.

### Prova senza chiave

Con `AI_ROUTER_DEMO=true` nell’ambiente di Compose, `docker compose up --build -d` usa esclusivamente modelli, prezzi e voti inventati. Su Windows puoi anche usare `avvia-demo.bat`; fuori da Docker, `python -m ai_router.main --demo`. La pagina segnala sempre questa modalità.

## Come funziona

La spiegazione completa, con diagrammi, limiti della correzione e checklist per GitHub, è in [Come funziona AI Router](docs/COME_FUNZIONA.md). In breve: **nessun LLM**; un encoder locale e un classificatore lineare analizzano la richiesta, mentre regole e dati pubblici compongono il prompt e scelgono il modello.

Un piccolo encoder di embedding (38 MB) trasforma il prompt in numeri; un classificatore lineare addestrato per AI Router ne stima tipo di lavoro, difficoltà e lunghezza della risposta. Il classificatore ha imparato da oltre 2.000 richieste d'esempio e da migliaia di richieste reali, conservate solo come numeri. Né l'encoder né il classificatore generano testo. Si carica quando apri la pagina e si toglie dalla memoria dopo 5 minuti senza richieste. Occupa poco:

| | Memoria |
| --- | --- |
| Programma in attesa | circa 65-95 MB |
| Mentre lo usi | circa 120 MB |

### Il prompt migliorato

Non basta riconoscere l'argomento: conta **che cosa deve restituire l'assistente**. Ecco la differenza anche con un refuso:

| Richiesta | Come cambia il prompt da copiare |
| --- | --- |
| «Crea un **prompt per** un reporti di ricerca» | Corregge «reporti» e chiede di restituire **solo un prompt riutilizzabile**, senza scrivere il report. Prevede campi come `[argomento]` e `[destinatari]`. |
| «Crea un **report di ricerca**» | Chiede direttamente il report: argomento se manca, domanda di ricerca, metodo, risultati, limiti, conclusioni e fonti verificabili. |

- Riconosce **63 tipi di risultato** in italiano e inglese: dal messaggio alla presentazione, dal sito al logo. Una domanda su un report non equivale a un ordine di scriverlo. Per richieste che non rientrano in questi schemi resta disponibile il classificatore locale.
- **Personalizza il prompt** mostra i dettagli utili per quel lavoro. Non devi compilarli tutti: gli essenziali diventano domande per l'assistente; per un prompt riutilizzabile restano segnaposto. Mentre scrivi, cambiano sia il testo da copiare sia le stime.
- L'intervento è conservativo: corregge un elenco chiuso di errori comuni e i refusi nel nome del risultato richiesto, non tutte le parole. Protegge codice e citazioni e aggiunge solo le parti adatte (ruolo, struttura, regole o materiale mancante). Non richiede un modello generativo sempre in memoria. Puoi sempre modificare il testo prima di copiarlo.

### Il modello consigliato

1. **Identifica il lavoro**: risultato richiesto, argomento, difficoltà, lunghezza e competenze necessarie. Se la richiesta è vaga lo segnala. Le 16 categorie del classificatore restano distinte dai 63 tipi di risultato.
2. **Valuta ogni modello su 17 competenze**. Riporta gli indici di Artificial Analysis e le classifiche di Arena a una scala comune, poi pesa le competenze in base al lavoro. Per un report, ad esempio, contano l'accuratezza dei fatti, i testi lunghi e la scrittura; per il *prompt* contano di più le istruzioni. Il punteggio è **relativo al catalogo per quel compito**: 100 è il modello migliore, non una percentuale di risposte corrette.
3. **Stima token, costo e attesa** per il prompt che copieresti davvero. Separa la risposta attesa dal ragionamento tipico del singolo modello. Il costo tiene conto anche dei token di ingresso.
4. **Sceglie senza rotazione casuale**. Difficoltà e priorità determinano una soglia di abilità e quanto vale la pena spendere o aspettare. Premia con un piccolo correttivo chi eccelle proprio nelle competenze richieste. Quando è raggiungibile nel gruppo ammesso dalla priorità, la soglia è vincolante; il consiglio non può essere battuto simultaneamente per abilità, prezzo e tempo. Tra le alternative propone una sola configurazione per famiglia.

A parità di richiesta e fornitori, **Risparmio** non costa più di **Bilanciato**; **Qualità** non propone una scelta con abilità inferiore a Bilanciato. Sono confronti tra stime, non tetti di spesa dell'API. L'ingranaggio permette di filtrare i fornitori.

**Immagini e video seguono un percorso separato**: confronta i generatori nella classifica Arena pertinente (per esempio grafica per un logo), mostra il migliore di ogni fornitore con la posizione nella classifica e non inventa token o prezzi. Se chiedi un *prompt per* produrre un'immagine, il primo consiglio è invece per scrivere il prompt; il generatore è il passo successivo.

Su computer la **mappa dei modelli** li mostra tutti: più in alto sono più capaci, più a sinistra costano meno. La linea unisce quelli che nessun altro batte su entrambe le cose.

### Confronto con la versione precedente

Prova locale del 28 dicembre 2026: **1.309 richieste reali**, stesso catalogo di 109 configurazioni di [Artificial Analysis](https://artificialanalysis.ai/) e nessun filtro sui fornitori. Per rendere il confronto omogeneo la tabella considera solo le **1.283 richieste** per le quali entrambe le versioni consigliano un modello di testo; per le altre 26 la nuova versione consiglia un generatore di immagini o video.

| Priorità | Quota di consigli alle 4 configurazioni più frequenti | Famiglie consigliate | Abilità specifica media (su 100) | Costo medio stimato per 1.000 richieste dello stesso mix |
| --- | ---: | ---: | ---: | ---: |
| Risparmio | 96,5% → 64,8% | 9 → 14 | 44 → 47 | 2,55 → 2,63 USD |
| Bilanciato | 89,0% → 36,2% | 9 → 16 | 50 → 59 | 7,56 → 10,49 USD |
| Qualità | 86,2% → 63,6% | 7 → 13 | 73 → 80 | 30,52 → 28,05 USD |

In **Bilanciato** la famiglia più frequente passa dal 67% al 26% dei consigli e i fornitori rappresentati da 5 a 9. La varietà non è gratuita: il costo *mediano per singola richiesta* sale da **0,00080 a 0,00561 USD**. Media e mediana sono diverse perché poche richieste lunghe incidono molto sul totale.

Per entrambe le scelte, vecchia e nuova, abbiamo usato la stessa scala di abilità (indici Artificial Analysis e classifiche [Arena](https://arena.ai/leaderboard), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) e le stesse stime di ingresso, difficoltà e lunghezza della risposta visibile; il ragionamento resta specifico di ogni modello. Questi numeri **descrivono il comportamento del router su questo campione**, non una prova indipendente di qualità: le risposte dei modelli non sono state generate né valutate e i costi non sono addebiti reali. Un altro catalogo, filtro o insieme di richieste può dare risultati diversi.

### Quanto sono affidabili le stime

Questi sono controlli sul **classificatore locale** con richieste escluse dal suo addestramento, non misure della qualità delle risposte dei modelli consigliati:

- Il **tipo di lavoro** è giusto nel 91% di 76 richieste di tutti i giorni e nel 65% di 1.309 richieste vere, molto più disordinate: lì spesso le categorie possibili sono più di una, e tra le prime due c'è quella giusta l'81% delle volte. Conosce solo italiano e inglese.
- La **difficoltà** è a non più di un gradino, su cinque, dal voto dato a mano nell'87% dei casi.
- La **lunghezza della risposta** è tra la metà e il doppio di quella vera nel 70% dei casi. Dipende molto dal modello: anche due IA diverse, sulla stessa richiesta, danno risposte così vicine solo nel 57% dei casi.
- **Token di ragionamento, costi e tempi sono ordini di grandezza**, non preventivi: il ragionamento è stimato dalle misure dei tempi, non contato sulla risposta futura.
- **La copertura di Arena varia.** Per esempio, i voti sulla scrittura creativa integrano l'indice generale. Con pochi voti la categoria pesa meno; se è stato valutato solo un altro livello di ragionamento della stessa famiglia, il suo voto è adattato. Un punteggio stimato non è una misura diretta di quel modello.

## Personalizzazione

| File | Cosa puoi cambiare |
| --- | --- |
| `.env` | Chiave, porta, minuti prima di liberare la memoria e intervalli di aggiornamento delle due fonti: vedi `.env.example` |
| `ai_router/tasks.json` | Competenze e loro fonti, pesi per tipo di lavoro, soglie, spesa e attesa per ogni priorità |
| `ai_router/deliverables.json` | Tipi di risultato in italiano e inglese: parole, ruolo, struttura, regole, competenze e campi da personalizzare |
| `tools/examples.json` | Richieste d'esempio per ogni tipo di lavoro e per ogni grado di difficoltà. Per migliorare il riconoscimento aggiungine altre ed esegui `python tools/train_tasks.py` (tre minuti) |
| `ai_router/improvements.json` | Requisiti per le richieste generiche e materiale da chiedere all'utente |
| `frontend/src/index.css` | Colori e arrotondamenti. Dopo la modifica ripeti `npm run build` in `frontend` |

## Il codice e i test

Vedi [Architettura e migrazione](docs/ARCHITETTURA.md) per l'albero, i contratti, i passaggi e i rischi. Il dominio non importa FastAPI, ONNX o client HTTP. Gli adapter di catalogo acquisiscono solo dati sui modelli. Il frontend gestisce impaginazione, stato della scheda e trasporto; non calcola la scelta del modello.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check ai_router tests tools router_main.py
cd frontend
npm ci
npm test
npm run lint
npm run build
```

I test Python usano dati inventati, fake locali o lo snapshot Arena incluso. I test JavaScript usano il test runner di Node senza nuove librerie. Non richiedono chiavi né completamenti AI. Per controllare la configurazione Compose senza esporre le variabili usa `docker compose --env-file .env.example config --quiet` su una copia priva di credenziali.

## Dati di Artificial Analysis

- La pagina cita sempre la fonte: è una condizione d'uso, non rimuoverla.
- La copia locale in `data/` è esclusa da git perché i dati grezzi non si possono ridistribuire.
- La chiave gratuita è per uso personale o interno. Per offrire AI Router ad altre persone, per esempio come sito pubblico, i [termini](https://artificialanalysiscdn.com/legal/ProDataPlatformTerms.pdf) richiedono il consenso scritto di Artificial Analysis (punto 2.5).

AI Router non è affiliato ad Artificial Analysis.

## Dati di Arena

Le [classifiche](https://arena.ai/leaderboard) sono di **Arena**. Il [dataset di origine](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset) è distribuito con licenza [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). La copia inclusa seleziona 28 classifiche e per ognuna conserva data, modello, organizzazione, punteggio arrotondato e numero dei voti quando disponibile. Abilità combinate, stime e raccomandazioni sono elaborazioni di **AI Router**, non risultati pubblicati da Arena o Artificial Analysis. Mantieni i crediti e i link alle fonti.

## Sicurezza

Il deploy predefinito è privato sul computer locale. Puoi impostare **`AI_ROUTER_TOKEN`**, distinto dalla chiave di Artificial Analysis. I client API lo inviano in `X-AI-Router-Token`; se il server è protetto la pagina lo chiede e lo mantiene solo in memoria fino alla ricarica. Non è più necessario, né supportato, compilare un token con `VITE_AI_ROUTER_TOKEN`. Non pubblicare la configurazione risolta di Compose: può contenere i valori di runtime.

Per esporre intenzionalmente il servizio a una rete servono un proxy HTTPS, autenticazione e limiti di traffico adatti; il token condiviso non è un sistema multiutente. Prima di qualunque esposizione pubblica controlla anche i termini dei fornitori di dati. I log applicativi sono JSON e non contengono prompt, token di accesso, chiavi o intestazioni HTTP.

## Licenza

Il programma è distribuito con **licenza MIT** (file [LICENSE](LICENSE)). Il piccolo modello in `ai_router/model` deriva da multilingual-e5-small di Microsoft, anch'esso con licenza MIT: vedi [ai_router/model/README.md](ai_router/model/README.md).

Per l'addestramento sono state usate le richieste di [arena-human-preference-140k](https://huggingface.co/datasets/lmarena-ai/arena-human-preference-140k) di LMArena, distribuite con licenza [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Nel programma ci sono solo i numeri ricavati (`tools/real_requests.npz`), non i testi.
