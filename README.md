# AI-ROUTER

`ai-router` è un'applicazione web progettata per gestire, smistare e ottimizzare le richieste verso diversi modelli di Intelligenza Artificiale. Il progetto offre un'interfaccia intuitiva realizzata in **NiceGUI** per configurare e monitorare il routing dei prompt.



## Requisiti minimi

Prima di iniziare, assicurati di avere installato sul tuo sistema:
- **Python** (versione 3.10 o superiore)
- **Node.js** e **npm** (per la build dei componenti frontend)


## Installazione e Preparazione

1. **Clona il repository:**
```bash
git clone [https://github.com/loremanno12/ai-router.git](https://github.com/loremanno12/ai-router.git)
cd ai-router

```

2. **Installa le dipendenze Python:**
```bash
pip install -r requirements.txt

```
3. **Entra nella cartella frontend:**
```bash
cd frontend

```

4. **Esegui la build del frontend:**
```bash
npm run build

```

---

## Configurazione

L'applicazione **non utilizza file `.env`** per le variabili d'ambiente. Tutta la configurazione (es. endpoint, modelli e regole di routing) viene gestita direttamente tramite i file di configurazione in formato **JSON** presenti all'interno del progetto.

> **Nota:** Verifica ed eventualmente personalizza i file `.json` di configurazione prima di avviare il server.

---

## Avvio dell'Applicazione

Per avviare l'applicazione, esegui semplicemente il comando:

```bash
python3 router_main.py

```

Una volta avviato il processo, l'interfaccia web (sviluppata con NiceGUI) sarà raggiungibile nel browser all'indirizzo:

👉 **`http://localhost:7860`**


## 📄 Licenza

Questo progetto è distribuito sotto **Licenza MIT**. Consulta il file [LICENSE](https://www.google.com/search?q=LICENSE) per maggiori informazioni.
