"""Riaddestra l'analisi dei prompt. Non serve per usare il programma.

    python tools/train_tasks.py

Va rifatto dopo aver cambiato gli esempi in `tools/examples.json` o le varianti in
`ai_router/resources/tasks.json`. Dura un paio di minuti e riscrive `ai_router/resources/reader/tasks.npz`.

Impara da due fonti:

- `examples.json`: richieste scritte per questo programma, facili da modificare. Sotto "tasks"
  sono divise per lavoro, sotto "difficulty" per voto, da 1 (banale) a 5 (da esperti);
- `real_requests.npz`: 1.309 richieste vere fatte ad altre IA, classificate a mano, e quanto
  sono state lunghe le risposte ad altre 10.000. Ci sono solo i numeri, non i testi. Vengono da
  "arena-human-preference-140k" di LMArena, i cui prompt hanno licenza CC BY 4.0:
  https://huggingface.co/datasets/lmarena-ai/arena-human-preference-140k
"""
import json
import os
import sys
from pathlib import Path

# Due soli processori: più lento, ma un portatile non si surriscalda
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ai_router.domain.analysis import TaskAnalyzer, load_tasks  # noqa: E402
from ai_router.domain.features import Learned  # noqa: E402
from ai_router.domain.text import detect_language, tidy  # noqa: E402
from ai_router.providers.local_model import OnDemandModel  # noqa: E402

EXAMPLES = Path(__file__).with_name("examples.json")
REAL_REQUESTS = Path(__file__).with_name("real_requests.npz")

VECTOR = 768  # i primi numeri vengono dal modello, poi ci sono gli indizi e le misure
VECTOR_WIDTH = 0.6  # quanto contano i numeri del modello rispetto agli indizi
SIGN_WIDTH = 0.35
EXAMPLE_WEIGHT = 0.5  # ogni esempio c'è due volte
REAL_WEIGHT = 2.0  # le richieste vere contano di più
BALANCE = 0.3  # quanto aiutare i lavori rari: con 0 vincerebbero sempre i più frequenti
STRENGTH = 1e-4  # tiene piccoli i pesi: altrimenti imparerebbe gli esempi a memoria
DIFFICULTY_STRENGTH = 1.0
RATED_WEIGHT = 2.0  # gli esempi con un voto contano il doppio delle richieste vere
STEPS = 700
FOLDS = 5
HARDEST = 5  # i voti di difficoltà vanno da 1 a 5


def read_rated(analyzer: TaskAnalyzer, rated: dict[str, list[str]]):
    """Le richieste con un voto. Servono soprattutto quelle difficili, rare tra quelle vere."""
    prompts = [(prompt, int(mark)) for mark, group in rated.items() for prompt in group]
    numbers = [analyzer.numbers(tidy(prompt, detect_language(prompt))) for prompt, _ in prompts]
    return np.array(numbers, dtype=np.float64), from_mark(np.array([mark for _, mark in prompts]))


def from_mark(marks: np.ndarray) -> np.ndarray:
    """Da un voto tra 1 e 5 a una difficoltà tra 0 e 1."""
    return (marks - 1) / (HARDEST - 1)


def read_examples(analyzer: TaskAnalyzer, examples: dict[str, list[str]]):
    """Ogni esempio due volte: com'è scritto e in minuscolo senza punteggiatura, come di fretta."""
    numbers, answers = [], []
    for answer, label in enumerate(analyzer.labels):
        for prompt in examples[label]:
            for form in (prompt, prompt.lower().rstrip("?!. ")):
                numbers.append(analyzer.numbers(tidy(form, detect_language(form))))
                answers.append(answer)
    return np.array(numbers, dtype=np.float64), np.array(answers)


class RealRequests:
    """Le richieste vere, adattate agli indizi e alle varianti di adesso."""

    def __init__(self, analyzer: TaskAnalyzer, path: Path = REAL_REQUESTS):
        with np.load(path) as saved:
            stored = {name: saved[name] for name in saved.files}
        self._columns = self._match(stored["signs"].tolist(), analyzer.signs, stored["numbers"].shape[1])
        known = np.isin(stored["labels"], analyzer.labels)
        places = {label: place for place, label in enumerate(analyzer.labels)}
        self.numbers = self._arrange(stored["numbers"][known].astype(np.float64))
        self.answers = np.array([places[label] for label in stored["labels"][known]])
        self.difficulty = from_mark(stored["levels"][known])
        # Imparati una volta sola da 10.000 richieste: i segnali (è codice? servono conoscenze
        # tecniche?...) e la lunghezza della risposta
        self.hints = (self._arrange(stored["hint_weights"].T).T, stored["hint_constants"])
        self.length = (self._arrange(stored["length_weights"][None])[0], stored["length_constant"])

    @staticmethod
    def _match(stored: list[str], wanted: tuple[str, ...], width: int) -> list[int]:
        """La colonna di ogni numero; -1 per un indizio nuovo, che le richieste vere non hanno."""
        signs = [VECTOR + stored.index(name) if name in stored else -1 for name in wanted]
        return [*range(VECTOR), *signs, *range(VECTOR + len(stored), width)]

    def _arrange(self, rows: np.ndarray) -> np.ndarray:
        return np.column_stack([rows, np.zeros(len(rows))])[:, self._columns]


class Scale:
    """Porta tutti i numeri alla stessa importanza e poi riporta i pesi ai numeri di partenza."""

    def __init__(self, numbers: np.ndarray, signs: int, hints):
        self._hints = hints
        self._centre = numbers.mean(axis=0)
        width = np.linalg.norm(numbers[:, :VECTOR] - self._centre[:VECTOR], axis=1).mean()
        self._scale = np.zeros(numbers.shape[1])  # le misure contano solo attraverso i segnali
        self._scale[:VECTOR] = VECTOR_WIDTH / width
        self._scale[VECTOR:VECTOR + signs] = SIGN_WIDTH

    def __call__(self, numbers: np.ndarray) -> np.ndarray:
        weights, constants = self._hints
        return np.column_stack([(numbers - self._centre) * self._scale, numbers @ weights + constants])

    def undo(self, weights: np.ndarray, constants: np.ndarray):
        plain, on_hints = weights[: len(self._scale)] * self._scale[:, None], weights[len(self._scale):]
        hint_weights, hint_constants = self._hints
        return (
            plain + hint_weights @ on_hints,
            constants - self._centre @ plain + hint_constants @ on_hints,
        )


def softmax(scores: np.ndarray) -> np.ndarray:
    powers = np.exp(scores - scores.max(axis=1, keepdims=True))
    return powers / powers.sum(axis=1, keepdims=True)


def learn_tasks(inputs: np.ndarray, answers: np.ndarray, count: int, importance: np.ndarray):
    """Pesi e costanti che danno più probabilità alla variante giusta (regressione logistica)."""
    inputs = np.column_stack([inputs, np.ones(len(inputs))])
    target = np.eye(count)[answers]
    importance = (importance / importance.sum())[:, None]
    decay = np.full((inputs.shape[1], 1), STRENGTH)
    decay[-1] = 0
    step = 1 / (np.linalg.eigvalsh(inputs.T @ (importance * inputs))[-1] / 2 + STRENGTH)

    weights = ahead = np.zeros((inputs.shape[1], count))
    for number in range(STEPS):  # discesa del gradiente accelerata (Nesterov)
        error = softmax(inputs @ ahead) - target
        moved = ahead - step * (inputs.T @ (importance * error) + decay * ahead)
        ahead = moved + (moved - weights) * number / (number + 3)
        weights = moved
    return weights[:-1], weights[-1]


def learn_line(numbers: np.ndarray, target: np.ndarray, importance: np.ndarray, strength: float):
    """Pesi e costante della retta che meglio segue `target` (regressione ridge)."""
    share = importance / importance.sum()
    centre, middle = share @ numbers, share @ target
    spread = np.sqrt(share @ (numbers - centre) ** 2) + 1e-9
    scaled = (numbers - centre) / spread
    gram = scaled.T @ (share[:, None] * scaled) + strength * np.eye(scaled.shape[1])
    weights = np.linalg.solve(gram, scaled.T @ (share * (target - middle))) / spread
    return weights, middle - centre @ weights


def task_names(labels: tuple[str, ...]) -> tuple[list[str], np.ndarray]:
    """I lavori e, per ogni variante, il posto del suo."""
    names = [label.split("/")[0] for label in labels]
    tasks = list(dict.fromkeys(names))
    return tasks, np.array([tasks.index(name) for name in names])


class Trainer:
    def __init__(self, analyzer: TaskAnalyzer, examples: dict[str, dict[str, list[str]]]):
        self.analyzer = analyzer
        self.examples, self.example_answers = read_examples(analyzer, examples["tasks"])
        self.rated, self.marks = read_rated(analyzer, examples["difficulty"])
        self.real = RealRequests(analyzer)
        self.tasks, self.task_of = task_names(analyzer.labels)

    def learn(self, chosen: np.ndarray):
        """Pesi per il lavoro e retta per la difficoltà, dagli esempi e dalle richieste vere scelte."""
        real, numbers = self.real, self.real.numbers[chosen]
        scale = Scale(numbers, len(self.analyzer.signs), real.hints)
        answers = np.concatenate([self.example_answers, real.answers[chosen]])
        importance = np.concatenate(
            [np.full(len(self.example_answers), EXAMPLE_WEIGHT), np.full(len(numbers), REAL_WEIGHT)]
        )
        share = np.bincount(self.task_of[answers], importance, len(self.tasks))
        importance *= (share[self.task_of[answers]] / share.mean()) ** -BALANCE
        weights = learn_tasks(
            np.vstack([scale(self.examples), scale(numbers)]),
            answers,
            len(self.analyzer.labels),
            importance,
        )
        difficulty = learn_line(
            np.vstack([numbers, self.rated]),
            np.concatenate([real.difficulty[chosen], self.marks]),
            np.concatenate([np.ones(len(numbers)), np.full(len(self.marks), RATED_WEIGHT)]),
            DIFFICULTY_STRENGTH,
        )
        return *scale.undo(*weights), difficulty

    def check(self) -> tuple[np.ndarray, np.ndarray]:
        """Le stime su richieste vere tenute fuori dall'addestramento, un quinto alla volta."""
        count = len(self.real.answers)
        order = np.random.default_rng(1).permutation(count)
        chances = np.zeros((count, len(self.analyzer.labels)))
        difficulty = np.zeros(count)
        for fold in range(FOLDS):
            test = np.zeros(count, bool)
            test[order[fold::FOLDS]] = True
            weights, constants, line = self.learn(~test)
            chances[test] = softmax(self.real.numbers[test] @ weights + constants)
            difficulty[test] = self.real.numbers[test] @ line[0] + line[1]
        return chances, difficulty


def widen(line, guessed: np.ndarray, target: np.ndarray):
    """Una stima prudente resta vicina alla media: la si allarga finché i lavori facili e quelli
    difficili sono tanti quanti nella realtà."""
    weights, constant = line
    spread = target.std() / guessed.std()
    return weights * spread, target.mean() + (constant - guessed.mean()) * spread


def main() -> None:
    examples = json.loads(EXAMPLES.read_text(encoding="utf-8"))
    analyzer = TaskAnalyzer(load_tasks(), OnDemandModel(threads=2))
    missing = [label for label in analyzer.labels if not examples["tasks"].get(label)]
    if missing:
        sys.exit(f"Mancano esempi per: {', '.join(missing)}")

    print("Leggo gli esempi...")
    trainer = Trainer(analyzer, examples)
    real = trainer.real
    print(f"Imparo {len(analyzer.labels)} varianti da {len(real.answers)} richieste vere e dagli esempi...")
    weights, constants, line = trainer.learn(np.ones(len(real.answers), bool))

    print("Controllo su richieste vere tenute da parte...")
    chances, guessed = trainer.check()
    by_task = chances @ np.eye(len(trainer.tasks))[trainer.task_of]
    right = trainer.task_of[real.answers]
    places = np.argsort(-by_task, axis=1)
    difficulty = widen(line, guessed, real.difficulty)

    Learned(
        analyzer.labels,
        analyzer.signs,
        np.column_stack([weights, difficulty[0], real.length[0]]),
        np.concatenate([constants, [difficulty[1], real.length[1]]]),
    ).save()
    print(f"Fatto. Tipo di lavoro giusto: {(places[:, 0] == right).mean():.0%}", end="")
    print(f" (tra i primi due: {(places[:, :2] == right[:, None]).any(axis=1).mean():.0%}).")
    print(f"Accordo con i voti di difficoltà dati a mano: {np.corrcoef(guessed, real.difficulty)[0, 1]:.2f} su 1.")


if __name__ == "__main__":
    main()
