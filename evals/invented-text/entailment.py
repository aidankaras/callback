"""Ask one small open entailment model the same questions, on two CPU threads.

    uv run --with onnxruntime --with tokenizers python evals/invented-text/entailment.py \
        --model MODEL                                  # the resume bullets: entailment.csv
    uv run --with onnxruntime --with tokenizers python evals/invented-text/entailment.py \
        --model MODEL --data RAGTRUTH --sources 30     # 30 test sources: entailment-ragtruth.csv

MODEL holds `model.onnx`, `tokenizer.json` and `config.json` of the model and revision named in
`README.md`. Text is refused unless "the source entails it" is the likeliest of the model's three
answers for at least one piece of the source; a source too long for one reading is cut into pieces
at line breaks. This is a comparison only: nothing in `core` runs a model, and `scripts/check.py`
counts the saved answers without running it again.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np  # pyright: ignore[reportMissingImports]
import onnxruntime  # pyright: ignore[reportMissingImports]
import pairs
import ragtruth
from tokenizers import Tokenizer  # pyright: ignore[reportMissingImports]

HERE = Path(__file__).resolve().parent
PIECE = 380  # tokens of source per reading; the model takes 512 with the sentence


class Model:
    def __init__(self, folder: Path) -> None:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(str(folder / "model.onnx"), options)
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        self.labels: dict[str, str] = config["id2label"]
        self.inputs = {i.name for i in self.session.get_inputs()}

    def answer(self, source: str, text: str) -> str:
        encoded = self.tokenizer.encode(source, text)
        feed = {
            "input_ids": np.array([encoded.ids], dtype=np.int64),
            "attention_mask": np.array([encoded.attention_mask], dtype=np.int64),
            "token_type_ids": np.array([encoded.type_ids], dtype=np.int64),
        }
        wanted = {k: v for k, v in feed.items() if k in self.inputs}
        return self.labels[str(int(np.argmax(self.session.run(None, wanted)[0][0])))]

    @lru_cache(maxsize=256)  # noqa: B019 - one model lives as long as the run
    def pieces(self, source: str) -> tuple[str, ...]:
        """The source in runs of whole lines of at most `PIECE` tokens; a longer
        line is cut between sentences."""
        units = [line[a:b] for line in source.splitlines() for a, b in ragtruth.sentences(line)]
        out: list[str] = []
        held: list[str] = []
        size = 0
        for unit in units:
            length = len(self.tokenizer.encode(unit).ids)
            if held and size + length > PIECE:
                out.append("\n".join(held))
                held, size = [], 0
            held.append(unit)
            size += length
        return (*out, "\n".join(held))

    def refuses(self, source: str, text: str) -> bool:
        return all(self.answer(piece, text) != "entailment" for piece in self.pieces(source))


def write(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def resume_bullets(model: Model) -> int:
    facts = {row.id: pairs.fact(row).text for row in pairs.load()}
    rows = [
        {**line, "entailment": int(model.refuses(facts[line["fact"]], line["bullet"]))}
        for line in pairs.build(pairs.load())
    ]
    write(HERE / "entailment.csv", ["fact", "supported", "kind", "entailment"], rows)
    return len(rows)


def ragtruth_sentences(model: Model, data: Path, sources: int) -> int:
    """The saved test sentences of a fixed random choice of sources."""
    only = ragtruth.picked(data, "test", sources)
    assert only is not None
    texts: dict[str, str] = {}
    with (data / "source_info.jsonl").open(encoding="utf-8") as lines:
        for record in map(json.loads, lines):
            if record["source_id"] in only:
                texts[record["source_id"]] = ragtruth.source_fact(record["source_info"]).text
    answers: dict[str, str] = {}
    with (data / "response.jsonl").open(encoding="utf-8") as lines:
        for record in map(json.loads, lines):
            answers[record["id"]] = record["response"]
    with (HERE / "ragtruth-test.csv").open(encoding="utf-8", newline="") as handle:
        rows: list[dict[str, Any]] = [r for r in csv.DictReader(handle) if r["source_id"] in only]
    for i, row in enumerate(rows):
        sentence = answers[row["response_id"]][int(row["start"]) : int(row["end"])]
        row["entailment"] = int(model.refuses(texts[row["source_id"]], sentence))
        if i % 100 == 0:
            print(f"{i} of {len(rows)}", flush=True)
    columns = ["response_id", "start", "entailment"]
    write(HERE / "entailment-ragtruth.csv", columns, rows)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--data", type=Path, help="the RAGTruth folder")
    parser.add_argument("--sources", type=int, default=30)
    args = parser.parse_args()
    model = Model(args.model)
    started = time.perf_counter()
    if args.data is None:
        count = resume_bullets(model)
    else:
        count = ragtruth_sentences(model, args.data, args.sources)
    print(f"{count} texts in {time.perf_counter() - started:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
