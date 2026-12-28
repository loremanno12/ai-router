"""Apertura dei modelli ONNX: niente telemetria e il minimo di memoria."""
import os
from pathlib import Path


def _required(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"File del modello mancante: {path}")
    return str(path)


def open_session(path: Path, threads: int):
    weights = _required(path)
    # ONNX legge questa scelta durante l'import: disabilitare dopo sarebbe troppo tardi.
    os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
    import onnxruntime  # import qui: così il server si avvia subito e parte leggero

    onnxruntime.disable_telemetry_events()
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    # Niente riserve né copie dei pesi: qualche millisecondo in più, ma metà memoria,
    # che poi torna davvero libera
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    options.add_session_config_entry("session.disable_prepacking", "1")
    return onnxruntime.InferenceSession(weights, options, providers=["CPUExecutionProvider"])


def open_tokenizer(path: Path):
    vocabulary = _required(path)
    from tokenizers import Tokenizer

    return Tokenizer.from_file(vocabulary)
