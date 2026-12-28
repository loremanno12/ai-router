"""Ricrea ciò che serve a correggere i refusi, in ai_router/resources/speller. Non serve per usare il programma.

    pip install onnx tokenizers numpy
    python tools/build_speller.py

1. Il vocabolario: parole italiane e inglesi con la frequenza media tra i sottotitoli di
   OpenSubtitles (come li distribuisce pyspellchecker) e Wikipedia, più i termini informatici
   raccolti da cspell e le parole degli esempi in tools/examples.json.
2. Il modello che sceglie la parola giusta in base alla frase: mmBERT-small (licenza MIT), ridotto ai
   80.000 pezzi di parole più usati in italiano e in inglese. Passa da 143 a 77 MB, e calcola la
   risposta solo per la parola nascosta invece che per tutta la frase.

Scarica circa 230 MB e dura un paio di minuti.
"""
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
import urllib.request
from itertools import pairwise
from pathlib import Path

# Due soli processori: scalderebbe troppo un portatile
os.environ.setdefault("RAYON_NUM_THREADS", "2")

import numpy as np  # noqa: E402
import onnx  # noqa: E402
from onnx import TensorProto, external_data_helper, helper, numpy_helper  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402

PIECES = 80_000
SPECIAL = ["<pad>", "<eos>", "<bos>", "<unk>", "<mask>"]  # nell'originale sono già i primi cinque
WORD_START = "\u2581"
ALIGNMENT = 65_536  # così i pesi si possono leggere dal disco senza copiarli in memoria
BIG = 100_000       # sotto questa misura (byte) un peso resta dentro model.onnx
STEPS_PER_ZIPF = 25
WORD = re.compile(r"[a-zàèéìíòóùúâêîôûäëïöüçñ]+(?:'[a-zàèéìíòóùúâêîôûäëïöüçñ]+)?")

HUB = "https://huggingface.co/onnx-community/mmBERT-small-ONNX/resolve/80c30b260b8c60d411beb0255f11bf52d214e483/"
WIKIPEDIA = "https://raw.githubusercontent.com/IlyaSemenov/wikipedia-word-frequency/2377836fe2f69574faa0fd419fc73acf074f4563/results/"
SUBTITLES = "https://raw.githubusercontent.com/barrust/pyspellchecker/14ec86570f5cebb5ee2f57499493471fe670dadb/spellchecker/resources/"
TERMS = "https://raw.githubusercontent.com/streetsidesoftware/cspell-dicts/00bbcc0b9370bfca6fbacf899ab7e8bc4ab18e9f/dictionaries/software-terms/dict/"
SOURCES = {
    "model.onnx": (HUB + "onnx/model_int8.onnx", "4eedffa3a23a763a1b89e2b0dc10309b134a58fe744de706339b3881cf1edab6"),
    "tokenizer.json": (HUB + "tokenizer.json", "609d8f4c067cd3950f88594c5a802616cea245823836ef5848ee4fc40aab5b6f"),
    "wiki-it.txt": (WIKIPEDIA + "itwiki-2022-08-30.txt", "8b635861b251145fb67e650c7b603f5bd5986651d48dd258240e00edfde7302e"),
    "wiki-en.txt": (WIKIPEDIA + "enwiki-2023-04-13.txt", "e2071140a49a6c40c732bd68c36836ef13c0978233fb3d5e1b2a3c2d34faef59"),
    "subtitles-it.json.gz": (SUBTITLES + "it.json.gz", "4c6e24595e59b4f802efa2d2e1d244c3d9ce645ae1b2622d4dc98b75ed30fe61"),
    "subtitles-en.json.gz": (SUBTITLES + "en.json.gz", "2474a48af86fd81dccea9edd0bba6cd36dd2ecedc0ae217cefcb233bba28613c"),
    "terms.txt": (TERMS + "softwareTerms.txt", "df709a2939b8ba686316fdbcb10f3ea1811005d6557e4730be45f7ce93ca0cf9"),
    "tools.txt": (TERMS + "software-tools.txt", "6e32f0c12f3c37b01f56b08c86e5d152dd6f8540e39d2e7119a6cda57824e257"),
}
LEAST_SEEN = {"it": 25, "en": 100}  # su Wikipedia: più in basso ci sono soprattutto refusi
EXPECTED = 2.6  # termini informatici e parole degli esempi: nelle richieste sono più comuni che nei libri
EXAMPLES = Path(__file__).resolve().parent / "examples.json"
TARGET = Path(__file__).resolve().parent.parent / "ai_router" / "resources" / "speller"


def download(name: str, folder: Path) -> Path:
    url, expected = SOURCES[name]
    target = folder / name
    if not target.exists():
        print("scarico", name)
        with urllib.request.urlopen(url) as response, open(target, "wb") as file:
            shutil.copyfileobj(response, file)
    if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
        raise SystemExit(f"{name} non è il file previsto: cancella {target} e riprova")
    return target


# --- Vocabolario ---


def frequencies(language: str, folder: Path) -> dict[str, float]:
    """Quota di ogni parola: media tra parlato (sottotitoli) e scritto (Wikipedia)."""
    subtitles = json.loads(gzip.decompress(download(f"subtitles-{language}.json.gz", folder).read_bytes()))
    wikipedia: dict[str, int] = {}
    with open(download(f"wiki-{language}.txt", folder), encoding="utf-8") as lines:
        for line in lines:
            word, _, count = line.rstrip("\n").rpartition(" ")
            wikipedia[word] = wikipedia.get(word, 0) + int(count)
    spoken, written = sum(subtitles.values()), sum(wikipedia.values())
    words = {word for word, count in wikipedia.items() if count >= LEAST_SEEN[language]} | set(subtitles)
    return {
        word: (subtitles.get(word, 0) / spoken + wikipedia.get(word, 0) / written) / 2
        for word in words if len(word) <= 24 and WORD.fullmatch(word)
    }


def other_words(folder: Path) -> set[str]:
    """Termini tecnici e parole delle richieste di esempio."""
    text = "\n".join(download(name, folder).read_text(encoding="utf-8") for name in ("terms.txt", "tools.txt"))
    found = set(re.findall(r"^[A-Za-z]{3,24}$", text, re.MULTILINE))
    for task, sentences in json.loads(EXAMPLES.read_text(encoding="utf-8"))["tasks"].items():
        if task != "unclear":  # lì ci sono anche lettere a caso
            found |= {word for sentence in sentences for word in re.findall(r"[^\W\d_]{3,24}", sentence)}
    return {word.lower() for word in found if WORD.fullmatch(word.lower())}


def save_lexicon(folder: Path) -> tuple[list[str], np.ndarray]:
    """Parole in ordine alfabetico e, per ogni lingua, la frequenza in scala Zipf."""
    shares = {language: frequencies(language, folder) for language in ("it", "en")}
    others = other_words(folder)
    words = sorted(set(shares["it"]) | set(shares["en"]) | others)
    steps = {language: np.zeros(len(words), np.uint8) for language in shares}
    for language, table in shares.items():
        for index, word in enumerate(words):
            if table.get(word) or word in others:
                zipf = 9 + math.log10(table.get(word) or 1e-9)
                zipf = max(zipf, EXPECTED) if word in others else zipf
                steps[language][index] = np.clip(round(STEPS_PER_ZIPF * (zipf + 1)), 1, 255)
    letters = np.frombuffer("\n".join(words).encode("utf-8"), np.uint8)
    np.savez_compressed(TARGET / "lexicon.npz", words=letters, **steps)
    return words, np.maximum(steps["it"], steps["en"]) / STEPS_PER_ZIPF - 1


# --- Pezzi di parole ---


def weigh_pieces(tokenizer: Tokenizer, words: list[str], zipf: np.ndarray) -> np.ndarray:
    """Quanto serve ogni pezzo per scrivere le parole del vocabolario."""
    weights = np.zeros(tokenizer.get_vocab_size())
    shapes = ((lambda word: word, 1.0), (str.capitalize, 0.2), (lambda word: "l'" + word, 0.05))
    for start in range(0, len(words), 20_000):
        part = words[start:start + 20_000]
        for shape, share in shapes:
            encodings = tokenizer.encode_batch([shape(word) for word in part], add_special_tokens=False)
            for offset, encoding in enumerate(encodings):
                np.add.at(weights, encoding.ids, share * 10 ** zipf[start + offset])
    return weights


def is_basic(piece: str) -> bool:
    """Caratteri latini, greci e cirillici, cifre, simboli e byte: servono a leggere qualsiasi testo."""
    if re.fullmatch(r"<0x[0-9A-F]{2}>", piece):
        return True
    letters = piece.replace(WORD_START, "")
    return len(letters) <= 1 and all(ord(c) < 0x500 or 0x2000 <= ord(c) < 0x2300 for c in letters)


def unions(piece: str, ranks: dict[tuple[str, str], int]) -> list[tuple[str, str]]:
    """Le coppie che BPE unisce, una dopo l'altra, per arrivare a `piece` partendo dalle lettere."""
    parts, used = list(piece), []
    while len(parts) > 1:
        rank, index = min((ranks.get(pair, math.inf), k) for k, pair in enumerate(pairwise(parts)))
        if rank == math.inf:
            break
        used.append((parts[index], parts[index + 1]))
        parts[index:index + 2] = [parts[index] + parts[index + 1]]
    return used


def choose_pieces(data: dict, weights: np.ndarray) -> list[int]:
    vocabulary = data["model"]["vocab"]
    names = {index: piece for piece, index in vocabulary.items()}
    ranks = {tuple(pair): rank for rank, pair in enumerate(data["model"]["merges"])}
    keep = {vocabulary[piece] for piece in SPECIAL} | {index for piece, index in vocabulary.items() if is_basic(piece)}
    for index in np.argsort(-weights, kind="stable"):
        if len(keep) >= PIECES or not weights[index]:
            break
        keep |= {vocabulary[piece] for pair in unions(names[int(index)], ranks) for piece in (*pair, "".join(pair))}
        keep.add(int(index))
    return sorted(keep)


def save_tokenizer(data: dict, kept: list[int]) -> None:
    names = {index: piece for piece, index in data["model"]["vocab"].items()}
    vocabulary = {names[index]: position for position, index in enumerate(kept)}
    # L'originale elenca anche unioni alternative che non avvengono mai: qui solo quelle vere
    ranks = {tuple(pair): rank for rank, pair in enumerate(data["model"]["merges"])}
    needed = {pair for piece in vocabulary if piece not in SPECIAL for pair in unions(piece, ranks)}
    data["model"]["vocab"] = vocabulary
    data["model"]["merges"] = [list(pair) for pair in sorted(needed, key=ranks.get) if "".join(pair) in vocabulary]
    data["added_tokens"] = [
        token | {"id": vocabulary[token["content"]]} for token in data["added_tokens"] if token["content"] in SPECIAL
    ]
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (TARGET / "tokenizer.json").write_text(text, encoding="utf-8")


# --- Modello ---


def only_hidden_words(graph: onnx.GraphProto, kept: list[int]) -> onnx.TensorProto:
    """Calcola la risposta solo nelle posizioni chieste, con un'unica copia della tabella dei pezzi."""
    weights = {tensor.name: tensor for tensor in graph.initializer}
    table = weights["model.embeddings.tok_embeddings.weight_quantized"]
    pieces = numpy_helper.to_array(table)[kept]
    table.CopyFrom(numpy_helper.from_array(pieces, table.name))
    bias = weights["decoder.bias"]
    bias.CopyFrom(numpy_helper.from_array(numpy_helper.to_array(bias)[kept], bias.name))

    producers = {output: node for node in graph.node for output in node.output}
    dense = next(node for node in graph.node if node.name.startswith("/head/dense/MatMul") and node.op_type == "MatMulInteger")
    quantize = producers[dense.input[0]]
    hidden = quantize.input[0]
    old = {"Transpose_3262", "model.embeddings.tok_embeddings.weight_transposed_DequantizeLinear", "/decoder/MatMul", "/decoder/Add"}
    removed = [node for node in graph.node if node.name in old]
    if len(removed) != len(old):
        raise SystemExit("La struttura del modello è cambiata: rivedere only_hidden_words")
    for node in removed:
        graph.node.remove(node)

    pick = helper.make_node("GatherND", [hidden, "positions"], ["hidden_words"], name="pick_hidden_words")
    graph.node.insert(list(graph.node).index(quantize), pick)
    quantize.input[0] = "hidden_words"
    scale, zero = "model.embeddings.tok_embeddings.weight_scale", "model.embeddings.tok_embeddings.weight_zero_point"
    graph.node.extend([
        helper.make_node("Transpose", ["/head/norm/Mul_output_0"], ["words_by_column"], perm=[1, 0]),
        helper.make_node("DynamicQuantizeLinear", ["words_by_column"], ["words_8bit", "words_scale", "words_zero"]),
        helper.make_node("MatMulInteger", [table.name, "words_8bit", zero, "words_zero"], ["match_integer"]),
        helper.make_node("Cast", ["match_integer"], ["match_float"], to=TensorProto.FLOAT),
        helper.make_node("Mul", ["words_scale", scale], ["match_scale"]),
        helper.make_node("Mul", ["match_float", "match_scale"], ["match"]),
        helper.make_node("Transpose", ["match"], ["match_by_row"], perm=[1, 0]),
        helper.make_node("Add", ["match_by_row", bias.name], ["logits"]),
        helper.make_node("LogSoftmax", ["logits"], ["log_probabilities"], axis=-1),
    ])
    graph.input.append(helper.make_tensor_value_info("positions", TensorProto.INT64, ["hidden", 2]))
    del graph.output[:]
    graph.output.append(helper.make_tensor_value_info("log_probabilities", TensorProto.FLOAT, ["hidden", len(kept)]))
    del graph.value_info[:]
    return table


def save_model(source: Path, kept: list[int]) -> None:
    """Riduce il modello e scrive i pesi in due file, entrambi sotto i 50 MB consigliati da GitHub."""
    model = onnx.load(source)
    table = only_hidden_words(model.graph, kept)
    onnx.checker.check_model(model)
    files = {"words.bin": bytearray(), "layers.bin": bytearray()}
    for tensor in model.graph.initializer:
        content = tensor.raw_data or numpy_helper.to_array(tensor).tobytes()
        if len(content) < BIG:
            continue
        name = "words.bin" if tensor is table or tensor.name == table.name else "layers.bin"
        file = files[name]
        file.extend(b"\0" * (-len(file) % ALIGNMENT))
        tensor.raw_data = content
        external_data_helper.set_external_data(tensor, name, offset=len(file), length=len(content))
        file.extend(content)
        tensor.data_location = TensorProto.EXTERNAL
        tensor.ClearField("raw_data")
    for name, content in files.items():
        (TARGET / name).write_bytes(content)
    (TARGET / "model.onnx").write_bytes(model.SerializeToString())


def main() -> None:
    folder = Path(tempfile.gettempdir()) / "ai-router-speller"
    folder.mkdir(exist_ok=True)
    TARGET.mkdir(parents=True, exist_ok=True)
    words, zipf = save_lexicon(folder)
    print(f"{len(words)} parole nel vocabolario")

    tokenizer_file = download("tokenizer.json", folder)
    weights = weigh_pieces(Tokenizer.from_file(str(tokenizer_file)), words, zipf)
    data = json.loads(tokenizer_file.read_text(encoding="utf-8"))
    kept = choose_pieces(data, weights)
    save_tokenizer(data, kept)
    save_model(download("model.onnx", folder), kept)
    print(f"{len(kept)} pezzi di parole tenuti")
    for path in sorted(TARGET.iterdir()):
        print(f"  {path.name}: {path.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
