# Novità delle versioni

## [2.0.0] - 29 dicembre 2026

Programma riscritto da capo: sceglie il modello su dati reali e si avvia con Docker Compose.

- **Modello consigliato** in base ad abilità, costo e tempo stimati, con i dati di Artificial Analysis e le classifiche di Arena. Tre priorità: Risparmio, Bilanciato e Qualità.
- **Prompt migliorato** da un modello linguistico su Groq, con una chiave gratuita, oppure composto dal programma senza inviare nulla.
- **Refusi e maiuscole** corretti sul computer. Le parole incerte si propongono, non si sostituiscono.
- **Immagini e video**: consiglia i generatori meglio classificati su Arena; il filtro comprende anche i fornitori che fanno solo quelli.
- **PC, Raspberry Pi e server ARM** a 64 bit con la stessa immagine.

**Per chi arriva dalla 1.x**: NiceGUI, Ollama, `router_main.py` e i file `models.json` e `rules.json` non ci sono più. Le impostazioni stanno nel file `.env`.

## [1.1.0] - 26 agosto 2026

- Pulsanti allineati e menu a tendina funzionanti.
- L'indice di confidenza mostra il valore calcolato, non più sempre il 100%.
- Corretto il blocco della pagina «React is not defined».

La 2.0.0 parte dalla 1.0.0: queste modifiche restano soltanto nella 1.1.0.

## [1.0.0] - 31 luglio 2026

- Prima versione: sceglie il modello confrontando la richiesta con esempi e regole in JSON e migliora il prompt con Ollama.

[2.0.0]: https://github.com/loremanno12/ai-router/releases/tag/v2.0.0
[1.1.0]: https://github.com/loremanno12/ai-router/releases/tag/v1.1.0
[1.0.0]: https://github.com/loremanno12/ai-router/releases/tag/v1.0.0
