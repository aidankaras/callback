"""The shipped grounding check, the same check with one part removed, and two simple baselines.

Every detector answers the same question about one piece of text and the facts
it should rest on: which tokens would you refuse it for? An empty list means
it was let through.

`shipped` calls `core.checks.grounding.check_bullet`, the function
`callback build` runs. The ablations call it too, with one ingredient swapped
out for the length of the call, so nothing here is a second implementation
that could drift from the tool.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from functools import lru_cache
from unittest.mock import patch

from core.aliases import canonicalize
from core.checks import grounding
from core.profile.models import Fact

Detector = Callable[[str, Sequence[Fact]], list[str]]

# `check_bullet` reports each finding as a sentence that opens with the token
# it is about, as Python writes it: 'Kafka' appears in no cited fact.
_QUOTED = re.compile(r"""^(?:claim )?('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")""")
_NEVER = re.compile(r"(?!)")
# The same answers, remembered: a source text can list thousands of tokens.
_canonicalize = lru_cache(maxsize=None)(canonicalize)


def token_of(detail: str) -> str:
    """The token a finding is about; the whole sentence when it opens with none."""
    found = _QUOTED.match(detail)
    return str(ast.literal_eval(found.group(1))) if found else detail


def shipped(text: str, facts: Sequence[Fact]) -> list[str]:
    with patch.object(grounding, "canonicalize", _canonicalize):
        verdict, findings = grounding.check_bullet(text, facts)
    if verdict is not grounding.Verdict.FAIL:
        return []
    return [token_of(f.detail) for f in findings]


@contextmanager
def _without(name: str, replacement: object) -> Iterator[None]:
    with patch.object(grounding, name, replacement):
        yield


def _equal(claimed: float, source: float, *, step: float | None = None) -> bool:
    return claimed == source


def no_rounding(text: str, facts: Sequence[Fact]) -> list[str]:
    """A printed number must equal a source number: "1.2M" no longer matches 1,234,000."""
    with _without("values_match", _equal):
        return shipped(text, facts)


def no_derived(text: str, facts: Sequence[Fact]) -> list[str]:
    """No recomputed figures: "by 25%" no longer rests on "from 640 to 480"."""
    return shipped(text, [f.model_copy(update={"derived": []}) for f in facts])


def no_name_forms(text: str, facts: Sequence[Fact]) -> list[str]:
    """No alias table lookups: "Postgres" no longer matches PostgreSQL."""
    with patch.object(grounding, "canonicalize", str.strip):
        verdict, findings = grounding.check_bullet(text, facts)
    return [token_of(f.detail) for f in findings] if verdict is grounding.Verdict.FAIL else []


def no_claim_words(text: str, facts: Sequence[Fact]) -> list[str]:
    """No fixed list of claim words such as "award", "promoted" or "recommended"."""
    with _without("_CLAIM_WORDS", _NEVER):
        return shipped(text, facts)


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_WORD = re.compile(r"[A-Za-z][\w+#.-]*")
_STARTS = re.compile(r"""^[\s\-*•"'(\[]*""")


@lru_cache(maxsize=4096)
def _source_tokens(text: str) -> tuple[frozenset[str], frozenset[str]]:
    numbers = frozenset(m.replace(",", "").rstrip(".") for m in _NUMBER.findall(text))
    words = frozenset(w.rstrip(".").casefold() for w in _WORD.findall(text))
    return numbers, words


def _source(facts: Sequence[Fact]) -> str:
    return "\n".join(f.text for f in facts)


def lookup(text: str, facts: Sequence[Fact]) -> list[str]:
    """The plain rule: every number and every capitalised word after the first
    word must stand somewhere in the source, spelled the same way."""
    numbers, words = _source_tokens(_source(facts))
    missing = [n for n in _NUMBER.findall(text) if n.replace(",", "").rstrip(".") not in numbers]
    start = _STARTS.match(text)
    first = start.end() if start else 0
    for found in _WORD.finditer(text):
        word = found.group().rstrip(".")
        if found.start() == first or not word[0].isupper() or word == "I":
            continue
        if word.casefold() not in words:
            missing.append(word)
    return missing


_PLAIN = re.compile(r"[a-z]{3,}")
_STOP = frozenset(
    [
        "the",
        "and",
        "for",
        "with",
        "are",
        "was",
        "were",
        "its",
        "this",
        "that",
        "they",
        "their",
        "has",
        "have",
        "from",
        "but",
        "not",
        "you",
        "your",
        "can",
        "which",
        "while",
        "there",
        "some",
        "more",
        "any",
        "all",
        "one",
        "who",
        "what",
        "when",
        "where",
        "how",
        "will",
        "would",
        "about",
        "into",
        "than",
        "then",
        "them",
        "his",
        "her",
        "she",
        "our",
        "out",
    ]
)


def novel_words(text: str, facts: Sequence[Fact]) -> tuple[float, list[str]]:
    """The share of content words that stand nowhere in the source, and those words."""
    _, known = _source_tokens(_source(facts))
    words = [w for w in _PLAIN.findall(text.casefold()) if w not in _STOP]
    new = [w for w in words if w not in known]
    return (len(new) / len(words) if words else 0.0), new


DETECTORS: dict[str, Detector] = {
    "shipped": shipped,
    "lookup": lookup,
    "no_rounding": no_rounding,
    "no_derived": no_derived,
    "no_name_forms": no_name_forms,
    "no_claim_words": no_claim_words,
}
