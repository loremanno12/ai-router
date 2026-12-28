# Ciò che corregge i refusi

**`lexicon.npz`** è il vocabolario: 585.000 parole italiane e inglesi con la loro frequenza, più i
termini informatici. Dice quali parole non esistono e a quali somigliano. Le frequenze vengono dai
sottotitoli di [OpenSubtitles](https://www.opensubtitles.org) (Lison e Tiedemann, 2016; tramite
[pyspellchecker](https://github.com/barrust/pyspellchecker)), da Wikipedia (tramite
[wikipedia-word-frequency](https://github.com/IlyaSemenov/wikipedia-word-frequency)) e dai termini
raccolti da [cspell](https://github.com/streetsidesoftware/cspell-dicts).

**Il modello** (`model.onnx`, `layers.bin`, `words.bin`, `tokenizer.json`) sceglie la parola giusta in
base alla frase. È una versione ridotta di
[mmBERT-small](https://huggingface.co/jhu-clsp/mmBERT-small) della Johns Hopkins University, a partire
dalla [conversione in ONNX](https://huggingface.co/onnx-community/mmBERT-small-ONNX). Legge la frase
nei due sensi e non genera testo. Modifiche rispetto all'originale:

- il vocabolario passa da 256.000 a 80.000 pezzi di parole, quelli usati in italiano e in inglese;
- la risposta si calcola solo per la parola nascosta, con un'unica copia della tabella dei pezzi;
- i pesi, già compressi a 8 bit, sono divisi in due file;
- il totale passa da 177 a 84 MB.

Licenza MIT per tutto (file `LICENSE`). Si ricrea con `python tools/build_speller.py`.
