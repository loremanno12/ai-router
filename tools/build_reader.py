"""Ricrea il modello che legge i prompt, in ai_router/resources/reader. Non serve per usare il programma.

    pip install onnx pyarrow tokenizers numpy
    python tools/build_reader.py

Parte da multilingual-e5-small (licenza MIT), che conosce 250.000 pezzi di parole in 100
lingue, e tiene solo quelli usati davvero in italiano, in inglese e nel codice. Il modello
passa da 470 a 35 MB senza perdere precisione. Dura qualche minuto e scarica 500 MB.
"""
import json
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

# Due soli processori: conta milioni di frasi e scalderebbe troppo un portatile
os.environ.setdefault("RAYON_NUM_THREADS", "2")

import numpy as np  # noqa: E402
import onnx  # noqa: E402
import pyarrow.parquet as parquet  # noqa: E402
from onnx import TensorProto, external_data_helper, helper  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402

PIECES = 32_000
SPECIAL = 4  # <s> <pad> </s> <unk> restano al loro posto
WORD_START = "\u2581"
ALIGNMENT = 65_536  # così i pesi si possono leggere dal disco senza copiarli in memoria
BIG = 100_000       # sotto questa misura (byte) un peso resta dentro model.onnx

# Oltre al risultato finale si legge quello a metà strada: insieme riconoscono meglio la
# richiesta, e il calcolo in più è zero
MIDDLE_LAYER = "/encoder/layer.7/output/LayerNorm/Add_1_output_0"

MODEL = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
CORPUS = "https://huggingface.co/datasets/Helsinki-NLP/opus-100/resolve/main/en-it/train-00000-of-00001.parquet"
TARGET = Path(__file__).resolve().parent.parent / "ai_router" / "resources" / "reader"


def download(url: str, target: Path) -> Path:
    if not target.exists():
        print("scarico", url.rsplit("/", 1)[-1])
        with urllib.request.urlopen(url) as response, open(target, "wb") as file:
            shutil.copyfileobj(response, file)
    return target


def count_pieces(tokenizer: Tokenizer, corpus: Path) -> np.ndarray:
    """Quante volte ogni pezzo compare in 2 milioni di frasi e nel codice di Python."""
    counts = np.zeros(tokenizer.get_vocab_size(), dtype=np.int64)
    texts = [
        side
        for row in parquet.read_table(corpus).column("translation").to_pylist()
        for side in (row["it"], row["en"])
    ]
    library = Path(json.__file__).resolve().parent.parent
    for path in sorted([*library.glob("*.py"), *library.glob("*/*.py")]):
        try:
            texts += [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (OSError, UnicodeDecodeError):
            continue
    for start in range(0, len(texts), 5000):
        for encoding in tokenizer.encode_batch(texts[start:start + 5000], add_special_tokens=False):
            np.add.at(counts, encoding.ids, 1)
    return counts


def is_basic_character(piece: str) -> bool:
    """Lettere latine, greche e cirilliche, cifre e simboli: servono a leggere qualsiasi parola."""
    letters = piece.replace(WORD_START, "")
    return len(letters) <= 1 and all(ord(c) < 0x500 or 0x2000 <= ord(c) < 0x2300 for c in letters)


def choose_pieces(vocabulary: list, counts: np.ndarray) -> list[int]:
    mask = len(vocabulary) - 1  # l'ultimo pezzo, <mask>, qui non si usa mai
    keep = set(range(SPECIAL))
    keep |= {i for i, (piece, _) in enumerate(vocabulary[:mask]) if is_basic_character(piece)}
    for index in np.argsort(-counts, kind="stable"):
        if len(keep) >= PIECES or counts[index] == 0:
            break
        if index < mask:
            keep.add(int(index))
    return sorted(keep)


def save_tokenizer(data: dict, kept: list[int]) -> None:
    data["model"]["vocab"] = [data["model"]["vocab"][index] for index in kept]
    data["added_tokens"] = [token for token in data["added_tokens"] if token["id"] < SPECIAL]
    data["truncation"] = data["padding"] = None
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (TARGET / "tokenizer.json").write_text(text, encoding="utf-8")


def save_model(source: Path, kept: list[int]) -> None:
    """Riduce la tabella delle parole e scrive i pesi in due file, entrambi sotto i 25 MB."""
    model = onnx.load(source)
    words = next(t for t in model.graph.initializer if t.name.endswith("word_embeddings.weight_quantized"))
    table = np.frombuffer(words.raw_data, dtype=np.uint8).reshape(tuple(words.dims))[kept]
    words.raw_data, words.dims[0] = table.tobytes(), len(kept)

    model.graph.node.append(helper.make_node("Identity", [MIDDLE_LAYER], ["middle"]))
    shape = ["batch", "words", table.shape[1]]
    model.graph.output.append(helper.make_tensor_value_info("middle", TensorProto.FLOAT, shape))
    onnx.checker.check_model(model)

    weights = {"words.bin": bytearray(), "layers.bin": bytearray()}
    for tensor in model.graph.initializer:
        if len(tensor.raw_data) < BIG:
            continue
        name = "words.bin" if tensor is words else "layers.bin"
        content = weights[name]
        content.extend(b"\0" * (-len(content) % ALIGNMENT))
        external_data_helper.set_external_data(tensor, name, offset=len(content), length=len(tensor.raw_data))
        content.extend(tensor.raw_data)
        tensor.data_location = TensorProto.EXTERNAL
        tensor.ClearField("raw_data")
    for name, content in weights.items():
        (TARGET / name).write_bytes(content)
    (TARGET / "model.onnx").write_bytes(model.SerializeToString())


def main() -> None:
    work = Path(tempfile.gettempdir()) / "ai-router-model"
    work.mkdir(exist_ok=True)
    TARGET.mkdir(parents=True, exist_ok=True)
    source = download(MODEL + "onnx/model_quantized.onnx", work / "e5.onnx")
    tokenizer_file = download(MODEL + "tokenizer.json", work / "e5-tokenizer.json")
    corpus = download(CORPUS, work / "corpus.parquet")

    counts = count_pieces(Tokenizer.from_file(str(tokenizer_file)), corpus)
    data = json.loads(tokenizer_file.read_text(encoding="utf-8"))
    kept = choose_pieces(data["model"]["vocab"], counts)
    save_tokenizer(data, kept)
    save_model(source, kept)
    print(f"{len(kept)} pezzi di parole tenuti")
    for path in sorted(TARGET.iterdir()):
        print(f"  {path.name}: {path.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
