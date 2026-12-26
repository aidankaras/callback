"""Run every detector on RAGTruth sentences and save the verdicts, without the text.

    uv run python evals/invented-text/ragtruth.py --data DIR --split train --sources 300
    uv run python evals/invented-text/ragtruth.py --data DIR --split test
    uv run python evals/invented-text/ragtruth.py --data DIR --split test --marks NEW

DIR holds `response.jsonl` and `source_info.jsonl` from
https://github.com/ParticleMedia/RAGTruth at the commit named in `protocol.md`; the
files' hashes are checked before anything runs. The rules here (what counts
as a sentence, as marked, as a source fact) were fixed in `protocol.md` before the
test split was opened.

NEW holds the `response.jsonl` of RAGTruth-Enhance, the same answers marked again (`protocol.md`,
addition of 2026-12-26). Its marks then take the place of RAGTruth's, and only what differs from
`ragtruth-test.csv` is saved, to `ragtruth-enhance.csv`. Beside it, `ragtruth-spans.csv` lists every
marked passage of both sets.

The repository keeps ids, character offsets and verdicts only. The text comes
from news articles, web pages and Yelp, whose terms are not RAGTruth's to
pass on.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from detectors import DETECTORS, novel_words

from core.checks.grounding import _TOKEN  # pyright: ignore[reportPrivateUsage]
from core.checks.numbers import parse_numbers
from core.profile.models import Fact, FactKind, Provenance, Quantity, Trust

HERE = Path(__file__).resolve().parent
SHA256 = {
    "response.jsonl": "e4c2e4ac24fff676d8984cc61c35d791612fadc58015335d97dd632375e18073",
    "source_info.jsonl": "0dffc26ea9f3c1c3d7c7e8336b56ef1646e3cec876edffcca3c9c624d12d578b",
}
# `RAGTruth-Enhance/dataset/response.jsonl` in the archive at doi.org/10.5281/zenodo.19249142.
ENHANCE_SHA256 = "f2ee6935862e54d757fa729120967e12d9e364671b95177a7ac2614ae16ad32b"
RUN = ("shipped", "lookup", "no_rounding", "no_name_forms", "no_claim_words")
COLUMNS = [
    "task",
    "source_id",
    "response_id",
    "start",
    "end",
    "marked",
    "implicit_only",
    "shipped",
    "lookup",
    "no_rounding",
    "no_name_forms",
    "no_claim_words",
    "novelty",
    "novelty_inside",
]
# What the new marks change. `response_id` and `start` say which sentence a row is about.
REMARKED = ["response_id", "start", "marked", "shipped", "lookup", "novelty_inside"]
SPANS = ["marks", "response_id", "start", "end", "visible"]
_VISIBLE = re.compile(r"\d|(?<![\w+#.-])[A-Z]")
_FIRST_WORD = re.compile(r"[^A-Za-z\d]*[A-Za-z][\w+#.-]*")
Labels = dict[str, list[dict[str, Any]]]
_CLOCK = re.compile(r"\b(\d{1,2}):(\d{1,2})\b")
_BREAK = re.compile(r"(?<=[.!?])[\"')]*\s+(?=[A-Z0-9\"'(])")


def flatten(value: Any, key: str = "") -> str:
    """A source as lines of "key: value" text."""
    if isinstance(value, dict):
        return "\n".join(flatten(v, k) for k, v in value.items())
    if isinstance(value, list):
        return "\n".join(flatten(v, key) for v in value)
    return f"{key}: {value}" if key else str(value)


def clock_forms(text: str) -> str:
    """Opening hours are stored as "9:0-22:30". Their 12-hour readings join the
    source, so a true "10:30 PM" has something to rest on."""
    forms: set[str] = set()
    for hour, minute in _CLOCK.findall(text):
        h, m = int(hour), int(minute)
        if h < 24 and m < 60:
            half = "AM" if h < 12 else "PM"
            forms.add(f"{h % 12 or 12}:{m:02d} {half} {h}:{m:02d}")
    return " ".join(sorted(forms))


def source_fact(source: Any) -> Fact:
    """The whole source as one confirmed fact, in the check's favour: every
    token counts as a listed entity and every number as a recorded quantity."""
    text = flatten(source)
    text = f"{text}\n{clock_forms(text)}"
    return Fact(
        id="source",
        kind=FactKind.EXPERIENCE_DETAIL,
        text=text,
        entities=sorted({t.rstrip(".") for t in _TOKEN.findall(text)}),
        numbers={f"n{i}": Quantity(value=n.value) for i, n in enumerate(parse_numbers(text))},
        provenance=Provenance(source="user:ragtruth", trust=Trust.USER_CONFIRMED),
    )


def sentences(text: str) -> Iterator[tuple[int, int]]:
    """Offsets of each sentence; a line break always ends one."""
    for line in re.finditer(r"[^\n]+", text):
        at = 0
        for gap in _BREAK.finditer(line.group()):
            yield line.start() + at, line.start() + gap.start()
            at = gap.end()
        yield line.start() + at, line.end()


def code(tokens: list[str], sentence: str, spans: list[tuple[int, int]]) -> int:
    """0: let through. 1: refused. 2: refused, and a refused token stands inside
    a marked span, given as offsets into the sentence."""
    if not tokens:
        return 0
    for token in tokens:
        for found in re.finditer(re.escape(token), sentence, re.IGNORECASE):
            if any(found.start() < end and found.end() > start for start, end in spans):
                return 2
    return 1


def picked(data: Path, split: str, count: int | None) -> set[str] | None:
    """A fixed random choice of `count` sources of a split; None means all."""
    if count is None:
        return None
    with (data / "response.jsonl").open(encoding="utf-8") as lines:
        records = [json.loads(line) for line in lines]
    ids = sorted({r["source_id"] for r in records if r["split"] == split})
    return set(random.Random(0).sample(ids, count))


def new_labels(data: Path, marks: Path) -> Labels:
    """The new marks by answer, after checking that they are about RAGTruth's own test answers:
    the same ids, sources and text, so that offsets mean the same, and none left without marks."""

    def read(folder: Path) -> dict[str, dict[str, Any]]:
        with (folder / "response.jsonl").open(encoding="utf-8") as lines:
            return {r["id"]: r for r in map(json.loads, lines) if r["split"] == "test"}

    ours = {i: r for i, r in read(data).items() if r["quality"] == "good"}
    theirs = read(marks)
    if ours.keys() != theirs.keys():
        sys.exit(f"{len(ours.keys() ^ theirs.keys())} answers are in only one of the two sets")
    for i, record in ours.items():
        if any(record[k] != theirs[i][k] for k in ("source_id", "response")):
            sys.exit(f"answer {i} differs between the two sets")
    return {i: r["labels"] for i, r in theirs.items()}


def visible(passage: str) -> bool:
    """Whether a passage holds something callback or the plain lookup could look at: a digit, or a
    capitalised word after its first word."""
    first = _FIRST_WORD.match(passage)
    after = passage[first.end() :] if first else passage
    return bool(re.search(r"\d", passage) or _VISIBLE.search(after))


def spans(data: Path, labels: Labels) -> Iterator[dict[str, object]]:
    """Every passage marked in the answers of `labels`, by RAGTruth's own marks and by those."""
    with (data / "response.jsonl").open(encoding="utf-8") as lines:
        answers = {r["id"]: r for r in map(json.loads, lines) if r["id"] in labels}
    first = {i: answers[i]["labels"] for i in labels}
    for name, marks in (("first", first), ("fuller", labels)):
        for i, found in marks.items():
            for x in sorted(found, key=lambda x: (x["start"], x["end"])):
                passage = answers[i]["response"][x["start"] : x["end"]]
                values = (name, i, x["start"], x["end"], int(visible(passage)))
                yield dict(zip(SPANS, values, strict=True))


def rows(
    data: Path, split: str, only: set[str] | None = None, labels: Labels | None = None
) -> Iterator[dict[str, object]]:
    """One row per sentence, by RAGTruth's marks or by `labels` in their place."""
    sources: dict[str, dict[str, Any]] = {}
    with (data / "source_info.jsonl").open(encoding="utf-8") as lines:
        for line in lines:
            record = json.loads(line)
            sources[record["source_id"]] = record
    facts: dict[str, Fact] = {}
    with (data / "response.jsonl").open(encoding="utf-8") as lines:
        for line in lines:
            record = json.loads(line)
            if record["split"] != split or record["quality"] != "good":
                continue
            sid = record["source_id"]
            if only is not None and sid not in only:
                continue
            marks = record["labels"] if labels is None else labels[record["id"]]
            if sid not in facts:
                facts[sid] = source_fact(sources[sid]["source_info"])
            for start, end in sentences(record["response"]):
                sentence = record["response"][start:end]
                if not re.search(r"\w", sentence):
                    continue
                hits = [x for x in marks if x["start"] < end and x["end"] > start]
                spans = [(x["start"] - start, x["end"] - start) for x in hits]
                row: dict[str, object] = {
                    "task": sources[sid]["task_type"],
                    "source_id": sid,
                    "response_id": record["id"],
                    "start": start,
                    "end": end,
                    "marked": int(bool(hits)),
                    "implicit_only": int(bool(hits) and all(x.get("implicit_true") for x in hits)),
                }
                for name in RUN:
                    row[name] = code(DETECTORS[name](sentence, [facts[sid]]), sentence, spans)
                share, new = novel_words(sentence, [facts[sid]])
                row["novelty"] = f"{share:.3f}"
                row["novelty_inside"] = int(code(new, sentence, spans) == 2)
                yield row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--split", choices=("train", "test"), required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--sources", type=int, help="a fixed random choice of this many sources")
    parser.add_argument("--marks", type=Path, help="folder with RAGTruth-Enhance's response.jsonl")
    args = parser.parse_args()
    if args.marks and args.split != "test":
        parser.error("the new marks cover the test split only")
    pinned = {args.data / name: expected for name, expected in SHA256.items()}
    if args.marks:
        pinned[args.marks / "response.jsonl"] = ENHANCE_SHA256
    for path, expected in pinned.items():
        found = hashlib.sha256(path.read_bytes()).hexdigest()
        if found != expected:
            sys.exit(f"{path} is not the pinned file: sha256 {found}")
    labels = new_labels(args.data, args.marks) if args.marks else None
    out = args.out or HERE / f"ragtruth-{'enhance' if args.marks else args.split}.csv"
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, REMARKED if args.marks else COLUMNS, extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        count = 0
        for row in rows(args.data, args.split, picked(args.data, args.split, args.sources), labels):
            writer.writerow(row)
            count += 1
    print(f"{count} sentences written to {out}")
    if labels is not None:
        with out.with_name("ragtruth-spans.csv").open("w", encoding="utf-8", newline="") as handle:
            passages = csv.DictWriter(handle, SPANS, lineterminator="\n")
            passages.writeheader()
            passages.writerows(spans(args.data, labels))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
