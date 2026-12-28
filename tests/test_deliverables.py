"""Che cosa chiede di creare la richiesta: lo stesso argomento può chiedere lavori diversi."""
import pytest

from ai_router.domain.deliverables import DeliverableReader, load_deliverables
from ai_router.domain.grammar import is_typo
from ai_router.domain.text import detect_language
from ai_router.providers.local_model import OnDemandModel

DATA = load_deliverables()


@pytest.fixture(scope="module")
def read():
    model = OnDemandModel()
    reader = DeliverableReader(DATA, is_word=lambda word: model.count_tokens(word) == 1)

    def run(sentence):
        return reader.read(sentence, detect_language(sentence))

    return run


@pytest.mark.parametrize(
    "sentence, kind, inside",
    [
        ("crea un report di ricerca", "research_report", None),
        ("come si scrive un report di ricerca?", "creation_guide", None),
        ("spiegami come si scrive un contratto di affitto", "creation_guide", None),
        ("how do I write a research report?", "creation_guide", None),
        ("Migliora questo prompt: crea un logo", "prompt_edit", None),
        ("Per il mio esame mi serve un prompt per un report di ricerca", "prompt", "research_report"),
        ("crea un prompt per un report di ricerca", "prompt", "research_report"),
        ("Crea un prompt dettagliato per redigere un report di ricerca", "prompt", "research_report"),
        ("Genera un prompt per creare un logo", "prompt", "logo"),
        ("Scrivi un programma che rinomina le foto", "code", None),
        ("Crea un report di ricerca sull'energia solare in Italia", "research_report", None),
        ("report di ricerca", "research_report", None),
        ("fammi un prompt per creare un sito web", "prompt", "website"),
        ("crea un sito web per la mia pizzeria", "website", None),
        ("scrivi un prompt che generi articoli di blog", "prompt", "article"),
        ("prompt per midjourney di un gatto astronauta", "prompt", "image"),
        ("scrivi un prompt per far scrivere a chatgpt un romanzo fantasy", "prompt", "book"),
        ("scrivi una mail al mio capo per chiedere ferie", "email", None),
        ("scrivi al mio capo un'email per chiedere ferie", "email", None),
        ("mi scrivi una lettera di disdetta per la palestra?", "letter", None),
        ("potresti crearmi un logo per la mia pizzeria", "logo", None),
        ("vorrei un piano di allenamento per dimagrire", "training", None),
        ("dammi un'idea per un business plan", "ideas", None),
        ("scrivi un business plan", "business_plan", None),
        ("fai una ricerca sulla rivoluzione francese", "research_report", None),
        ("fammi un riassunto di questo report", "summary", None),
        ("scrivi il codice html per una landing page", "website", None),
        ("scrivi una funzione python che genera report", "code", None),
        ("scrivi uno script per un video su youtube", "screenplay", None),
        ("scrivi un volantino per la festa", "ad_copy", None),
        ("crea un volantino per la festa", "poster", None),
        ("scrivi il testo di una canzone d'amore", "verse", None),
        ("crea una bozza di contratto di affitto", "contract", None),
        ("crea la struttura di una tesi", "thesis", None),
        ("Sono uno studente di economia. Scrivimi un tema sulla globalizzazione.", "essay", None),
        ("rimuovi lo sfondo da questa foto", "image_edit", None),
        ("disegna un gatto", "illustration", None),
        ("disegna il grafico di una funzione", "chart", None),
        ("write a research report on solar energy", "research_report", None),
        ("create a prompt for a research report", "prompt", "research_report"),
        ("a research report prompt for ChatGPT", "prompt", "research_report"),
        ("can you write my boss an email asking for a raise?", "email", None),
        ("I need a logo for my bakery", "logo", None),
        ("make a video of a dancing robot", "video", None),
        ("draft a contract between a freelancer and a client", "contract", None),
    ],
)
def test_the_result_asked_for_is_recognised(read, sentence, kind, inside):
    wanted, _ = read(sentence)
    assert wanted is not None and wanted.kind.id == kind
    assert (wanted.inside.kind.id if wanted.inside else None) == inside


@pytest.mark.parametrize(
    "sentence",
    [
        "Spiegami i report di ricerca",
        "Correggi report di ricerca",
        "Traduci in inglese: crea un report di ricerca",
        '"Crea un prompt per un report"',
        "Spiegami questo testo. Crea un logo per il parco.",
        "Rewrite my draft: Create a research report",
        "Explain research report structure",
        "What is a research report",
        "What is a business plan?",
        "correggi questo report",
        "riassumi questo report",
        "summarize this article",
        "Il report di ricerca è pronto, correggilo",
        "Email: gentile cliente, la informo che il pacco è partito",
        "voglio leggere un report sul clima",
        "dammi tre idee per un regalo",
        "crea una tabella sql per gli utenti",
        "crea test unitari per questa funzione",
        "write unit tests for this function",
        "modifica il file di configurazione",
        "ciao come stai",
    ],
)
def test_questions_and_work_on_existing_text_create_nothing(read, sentence):
    assert read(sentence).wanted is None


@pytest.mark.parametrize(
    "sentence, corrected, kind",
    [
        ("crea un prompt per un reporti di ricerca", "crea un prompt per un report di ricerca", "prompt"),
        ("crae un report sulle vendite", "crea un report sulle vendite", "report"),
        ("scirvi una poesa sul mare", "scrivi una poesia sul mare", "verse"),
        ("crea un promt per un articlo di blog", "crea un prompt per un articolo di blog", "prompt"),
        ("scrivi una mial al mio capo", "scrivi una mail al mio capo", "email"),
    ],
)
def test_a_misspelled_name_is_corrected(read, sentence, corrected, kind):
    wanted, request = read(sentence)
    assert request == corrected and wanted.kind.id == kind


@pytest.mark.parametrize(
    "sentence, corrected, kind, inside",
    [
        ("vorrei un piano di allenamendo per la palestra", "vorrei un piano di allenamento per la palestra", "training", None),
        ("write a reserch report about climate change", "write a research report about climate change", "research_report", None),
        ("crea un prompt per un piano di allenamendo", "crea un prompt per un piano di allenamento", "prompt", "training"),
    ],
)
def test_a_typo_does_not_hide_the_more_precise_result(read, sentence, corrected, kind, inside):
    wanted, request = read(sentence)
    assert request == corrected and wanted.kind.id == kind
    assert (wanted.inside.kind.id if wanted.inside else None) == inside


def test_correction_does_not_change_a_result_that_is_already_precise(read):
    for sentence in ("scrivi un post per instagram sulla mia pizzeria", "crea un report sulle vendite del trimestre"):
        assert read(sentence).request == sentence


def test_real_words_are_not_corrected(read):
    for sentence in ("crea un report sulle reparti dell'ospedale", "scrivi una lettura del testo"):
        assert read(sentence).request == sentence


def test_details_are_what_follows_the_name(read):
    wanted, _ = read("Crea un report di ricerca sull'energia solare in Italia")
    assert wanted.details.strip() == "sull'energia solare in Italia"
    wanted, _ = read("crea un prompt per un report di ricerca sul diabete")
    assert wanted.inside.details.strip() == "sul diabete"


@pytest.mark.parametrize(
    "word, right, expected",
    [
        ("reporti", "report", True),
        ("promt", "prompt", True),
        ("propmt", "prompt", True),
        ("raport", "report", True),
        ("report", "report", False),
        ("treport", "report", False),
        ("reportage", "report", False),
    ],
)
def test_typos_are_one_letter_away(word, right, expected):
    assert is_typo(word, right) is expected


def test_every_kind_is_complete_in_both_languages():
    texts, fields = DATA["texts"], DATA["fields"]
    for kind in DATA["kinds"]:
        assert kind["label"]["it"] and kind["label"]["en"]
        assert 0 <= kind["difficulty"] <= 1 and kind["answer_tokens"] > 0
        if "role" in kind:
            assert kind["role"]["it"].strip() and kind["role"]["en"].strip()
        for section in ("parts", "rules"):
            if section in kind:
                assert len(kind[section]["it"]) == len(kind[section]["en"]) > 0
        for name in kind.get("fields", []):
            assert name.rstrip("!") in fields
    for item in fields.values():
        for part in ("label", "hint", "ask"):
            assert item[part]["it"] and item[part]["en"]
    assert all(texts["ask"][language].count("{items}") == 1 for language in ("it", "en"))
