# Il modello che legge i prompt

È una versione ridotta di
[multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) di Microsoft,
distribuita con licenza MIT (file `LICENSE`), a partire dalla
[conversione in ONNX](https://huggingface.co/Xenova/multilingual-e5-small) di Xenova.

Modifiche rispetto all'originale:

- il vocabolario passa da 250.002 a 32.000 pezzi di parole: restano quelli più usati in
  italiano, in inglese e nel codice, e tutti i caratteri latini, greci e cirillici;
- oltre al risultato finale si legge anche quello di uno strato intermedio;
- i pesi, già compressi a 8 bit, sono divisi in due file;
- il totale passa da 470 a 38 MB.

Si ricrea con `python tools/build_reader.py`.

Il file `tasks.npz` è invece di AI Router (licenza MIT): contiene i pesi che, dai vettori del
modello, riconoscono il tipo di lavoro e stimano difficoltà e lunghezza della risposta. Si
ricrea con `python tools/train_tasks.py`.
