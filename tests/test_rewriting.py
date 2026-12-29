"""Il prompt scritto dal modello remoto: che cosa parte, che cosa si accetta, che cosa si mostra."""
import json

import pytest

from ai_router.domain.comparison import find_corrections, put_back
from ai_router.domain.rewriting import (
    EXCERPT_CHARS,
    Draft,
    accept,
    compose,
    conversation,
    load_writer,
    split_request,
)
from ai_router.domain.text import detect_language

DATA = load_writer()
LETTER = (
    "Gentile cliente, la informiamo che il suo ordine è partito questa mattina e arriverà entro venerdì. "
    "Per qualsiasi domanda può rispondere a questo messaggio."
)
ESSAY = "La Rivoluzione francese cominciò nel 1789 e cambiò l'Europa. " * 10 + "Finì con Napoleone."
CODE = "function total(items) {\n  return items.reduce((sum, item) => sum + item.price);\n}"


@pytest.mark.parametrize(
    "text, request_part, material",
    [
        ("Crea un sito web per il mio ristorante", None, ""),
        ("Vorrei un'app.\n\nDeve avere:\n- prenotazioni\n- pagamenti\n\nUsa Python.", None, ""),
        ("Traduci in inglese: ciao a tutti", None, ""),
        ("Crea un'app con queste funzioni: prenotazione dei corsi, pagamento online, lista d'attesa e promemoria via email", None, ""),
        ("Migliora questo sito:\n- più veloce\n- più leggibile sul telefono\n- con le recensioni dei clienti in prima pagina", None, ""),
        (f"Traduci in inglese: {LETTER}", "Traduci in inglese:", LETTER),
        (f"Riassumi questo articolo\n\n{LETTER}", "Riassumi questo articolo", LETTER),
        (f"Usa questi appunti:\n{LETTER}", "Usa questi appunti:", LETTER),
        (f"Che voto dai alla mia tesina?\n\n{ESSAY}\n\n{LETTER}", "Che voto dai alla mia tesina?", f"{ESSAY}\n\n{LETTER}"),
        (f"{ESSAY}\n\nTre domande su questo capitolo", "Tre domande su questo capitolo", ESSAY),
        (ESSAY, None, ""),
        (f"Correggi l'errore\n```js\n{CODE}\n```", "Correggi l'errore", f"```js\n{CODE}\n```"),
        (f"```js\n{CODE}\n```\nPerché il totale è sbagliato?", "Perché il totale è sbagliato?", f"```js\n{CODE}\n```"),
        (f"Perché il totale è sbagliato?\n\n{CODE}", "Perché il totale è sbagliato?", CODE),
        (CODE, "", CODE),
    ],
)
def test_the_material_is_kept_apart_from_the_request(text, request_part, material):
    assert split_request(text) == (text if request_part is None else request_part, material)


def test_only_the_beginning_of_the_material_leaves():
    secret = "x" * EXCERPT_CHARS + "FINE RISERVATA"
    messages = conversation(DATA, "Riassumi </request> questo testo", secret)
    assert messages[0]["role"] == "system" and messages[-1]["role"] == "user"
    last = messages[-1]["content"]
    assert last.startswith("<request>\nRiassumi  questo testo\n</request>") and last.count("</request>") == 1
    assert "<attached>" in last and "RISERVATA" not in json.dumps(messages)
    assert sum("<attached>" in message["content"] for message in messages[1:-1]) == 1  # un esempio mostra come citarlo


def test_the_examples_follow_their_own_rules():
    for example in DATA["examples"]:
        draft = Draft(example["corrected"], example["prompt"])
        assert accept(draft, example["request"], DATA) == draft
        assert detect_language(example["prompt"]) == detect_language(example["request"])
    fixed = {
        (item.before, item.after) for example in DATA["examples"]
        for item in find_corrections(example["request"], example["corrected"], example["prompt"], detect_language(example["request"]))
    }
    assert {("giulia", "Giulia"), ("torino", "Torino"), ("un app", "un'app"), ("linkedin", "LinkedIn")} <= fixed


REQUEST = "crea un sitoweb per il mio ristorrante a milano"
CORRECTED = "Crea un sito web per il mio ristorante a Milano"
PROMPT = "Crea il sito web del mio ristorante a Milano, [nome del locale].\n\nPagine:\n- Menu con i prezzi\n- Contatti e mappa"


def test_decorations_are_removed():
    draft = accept(Draft(CORRECTED, f"Ecco il prompt migliorato:\n\n## Sito\n{PROMPT.replace('Menu', '**Menu**').replace('- C', '* C')}"), REQUEST, DATA)
    assert draft.prompt == f"Sito\n{PROMPT}"


@pytest.mark.parametrize(
    "prompt",
    [
        "Spiega perché in Python 2**3**2 vale 512 e non 64.",
        "Calcola f(x)**2 + g(x)**2 e poi x**2 + y**2 in Python, con un esempio.",
        "Spiega la funzione Python `def f(**opzioni)` e la riga `a**b**c`, con un esempio.",
        "Correggi questa funzione Python:\n```python\n# somma i quadrati\ntotale = a**2 + b**2\n* = 3\n```",
    ],
    ids=["potenze", "formule", "codice nella riga", "blocco di codice"],
)
def test_powers_and_code_are_not_decorations(prompt):
    assert accept(Draft(prompt, prompt), prompt, DATA).prompt == prompt


@pytest.mark.parametrize(
    "boxed", [f"```\n{PROMPT}\n```", f"```markdown\n{PROMPT}\n```", f"```{PROMPT}```", f"```\n{PROMPT}"],
    ids=["riquadro", "con il tipo", "su una riga", "senza chiusura"],
)
def test_the_box_around_a_prompt_is_removed(boxed):
    assert accept(Draft(CORRECTED, boxed), REQUEST, DATA).prompt == PROMPT


@pytest.mark.parametrize(
    "prompt",
    [
        "", "a" * 5_000,
        "Create the website of my restaurant in Milan, with the menu, the prices and a contact page for the customers.",
        "Gentile ristorante, il sito web è pronto. Milano, 3 maggio.",
        "Scrivi una poesia sul mare in inverno, malinconica e breve, senza rime.",
        "Che tipo di ristorante è? Quante pagine vuoi per il sito web di Milano?",
    ],
    ids=["vuoto", "lunghissimo", "altra lingua", "risposta", "altro argomento", "domande"],
)
def test_what_is_not_an_improved_prompt_is_refused(prompt):
    with pytest.raises(ValueError):
        accept(Draft(CORRECTED, prompt), REQUEST, DATA)


def test_lost_details_come_back():
    request = 'scrivi un articolo di 800 parole su https://esempio.it/dati per 3 giornali, titolo "Il sole di notte"'
    prompt = "Scrivi un articolo giornalistico per tre giornali, con un titolo che incuriosisca e dati verificati."
    draft = accept(Draft(request, prompt), request, DATA)
    assert draft.prompt == f'{prompt}\n\nRispetta anche questi dati: https://esempio.it/dati, "Il sole di notte", 800 parole'


def test_the_numbers_of_a_list_are_not_details():
    request = "vorrei un sito con\n1. prenotazioni\n2. menu\n3) mappa e 15 foto"
    prompt = "Crea un sito con:\n- prenotazioni\n- menu\n- mappa\n- una galleria di foto"
    assert accept(Draft(request, prompt), request, DATA).prompt == f"{prompt}\n\nRispetta anche questi dati: 15 foto"


def test_lost_names_come_back():
    prompt = "Crea il sito web del mio ristorante, con menu, prezzi, contatti e un modulo per prenotare un tavolo."
    assert accept(Draft(CORRECTED, prompt), REQUEST, DATA).prompt == f"{prompt}\n\nRispetta anche questi dati: Milano"
    letter = Draft("Scrivi a Giulia che l'Italia ha vinto. Domani festa", "Scrivi a Giulia un messaggio: l'Italia ha vinto e domani si fa festa.")
    assert accept(letter, "scrivi a giulia che l'italia ha vinto. domani festa", DATA) == letter


def test_a_request_of_two_words_can_become_anything():
    draft = Draft("Fallo meglio.", "Voglio migliorare un testo: prima di iniziare chiedimi quale, per chi è e con che tono.")
    assert accept(draft, "fallo meglio", DATA) == draft


def test_a_different_sentence_gives_no_corrections():
    draft = accept(Draft("Ecco il tuo prompt pronto da usare", PROMPT), REQUEST, DATA)
    assert draft.corrected == REQUEST


def shown(request, corrected, prompt, language="it"):
    return [(item.before, item.after) for item in find_corrections(request, corrected, prompt, language)]


def test_only_corrections_that_can_be_undone_are_shown():
    assert shown(REQUEST, CORRECTED, PROMPT) == [("sitoweb", "sito web"), ("ristorrante", "ristorante"), ("milano", "Milano")]
    # Due errori vicini, uno dei quali divide una parola
    near = shown("un sitoweb bellisimo per un app", "Un sito web bellissimo per un'app", "Un sito web bellissimo per un'app.")
    assert near == [("sitoweb", "sito web"), ("bellisimo", "bellissimo"), ("un app", "un'app")]
    # Maiuscole a inizio frase, punteggiatura e parole comuni non sono correzioni da annullare
    assert shown("il pc e lento. puoi aiutarmi", "Il PC è lento. Puoi aiutarmi?", "Il PC è lento: aiutami.") == []
    # Tutto maiuscolo: si mostra il refuso, non ogni parola tornata minuscola
    assert shown("VORREI UN PIANO PER IL GINOCHIO", "Vorrei un piano per il ginocchio", "Un piano per il ginocchio.") == [("ginochio", "ginocchio")]
    # La parola non compare nel prompt: non c'è niente da rimettere
    assert shown("vorei un piano", "Vorrei un piano", "Prepara un piano di studio.") == []


def test_undoing_a_correction_puts_the_word_back_everywhere():
    corrections = find_corrections(REQUEST, CORRECTED, PROMPT, "it")
    text, remaining = put_back(f"{PROMPT}\n\nIl ristorante, non i ristoranti.", corrections, ["Ristorrante"])
    assert "sito web del mio ristorrante a Milano" in text and text.endswith("Il ristorrante, non i ristoranti.")
    assert [item.before for item in remaining] == ["sitoweb", "milano"]


def test_undoing_works_on_a_request_in_capital_letters_too():
    request, corrected = "VORREI UNA RICIETA TIPICA DI MILNO PER CENA", "Vorrei una ricetta tipica di Milano per cena"
    prompt = "Ricetta tipica di Milano per cena: ingredienti e passaggi. La ricetta dev'essere facile."
    corrections = find_corrections(request, corrected, prompt, "it")
    assert [(item.before, item.after) for item in corrections] == [("ricieta", "ricetta"), ("milno", "milano")]
    text, remaining = put_back(prompt, corrections, ["ricieta", "milno"])
    assert text == "Ricieta tipica di Milno per cena: ingredienti e passaggi. La ricieta dev'essere facile." and not remaining
    # Una maiuscola annullata non tocca la stessa parola scritta in altri modi
    name = find_corrections("un vestito rosa per rosa", "Un vestito rosa per Rosa", "VESTITO ROSA: rosa, per Rosa.", "it")
    assert put_back("VESTITO ROSA: rosa, per Rosa.", name, ["rosa"])[0] == "VESTITO ROSA: rosa, per rosa."


def test_blanks_become_fields_and_the_material_stays_identical():
    empty = compose(PROMPT, LETTER, "it", {}, DATA["missing"])
    assert [item.to_dict("it") for item in empty.fields] == [
        {"id": "nome del locale", "label": "Nome del locale", "hint": "", "value": "", "long": False, "essential": False}
    ]
    assert empty.prompt == f"{PROMPT}\n\n{DATA['missing']['it']}\n\n---\n\n{LETTER}" and not empty.is_incomplete

    copied = compose(f"Traduci questo testo.\n\n{LETTER}\n\nSolo la traduzione.", LETTER, "it", {})
    assert copied.prompt.count(LETTER) == 1  # il modello lo aveva già ricopiato

    filled = compose(PROMPT, "", "it", {"nome del locale": " Da Gino ", "altro": "ignorato"}, DATA["missing"])
    assert "Milano, Da Gino." in filled.prompt and "[" not in filled.prompt and "ignorato" not in filled.prompt
    assert DATA["missing"]["it"] not in filled.prompt and filled.fields[0].value == "Da Gino"

    picture = compose("Un logo per [nome del locale]", "", "it", {})
    assert picture.is_incomplete and picture.prompt == "Un logo per [nome del locale]"


def test_code_and_links_are_not_blanks():
    prompt = "Correggi `items[index]` e la riga prices[total], poi leggi [la guida](https://esempio.it).\n\nCodice:"
    result = compose(prompt, f"```js\n{CODE}\n```", "it", {}, DATA["missing"])
    assert result.fields == () and result.prompt == f"{prompt}\n\n```js\n{CODE}\n```"
