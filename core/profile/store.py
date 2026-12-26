"""Persistence and admission control for candidate facts.

Two invariants are enforced here rather than by convention:
facts that would record a legally sensitive attribute are refused, and an
identifier is never silently overwritten. Every way `add_fact` and
`load_facts` can fail -- an escape outside the data home, a missing or
unreadable file, invalid YAML, a malformed fact, a duplicate id, a sensitive
field -- surfaces as `StoreError`, so a caller can catch one type and know it
has seen every failure; see `StoreError` for the full list this closes.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Hashable, Iterator
from typing import Any, cast

import yaml
from pydantic import ValidationError

from core.aliases import canonicalize
from core.errors import load_yaml, yaml_problem
from core.paths import OutsideHomeError, resolve_inside, write_private
from core.profile.models import Dates, Derivation, Fact, Provenance, Quantity, Trust

FACTS_FILE = "facts.yaml"

# Every pattern here targets self-attribution or an explicit field label (e.g.
# "date of birth:", "I am married"), never a bare topic word. callback is not a
# classifier that infers intent from a topic; it is a refusal of a candidate
# recording their own protected attributes. A bare word like "race", "married",
# "disabled" or "religious" collides constantly with ordinary technical and
# academic vocabulary ("race condition", "married two datasets", "disabled
# legacy flow", "Religious Studies") — refusing those teaches the user the tool
# is broken, which is worse than not screening at all. Equally, a label must
# not promise more than its pattern delivers: "salary history" previously
# matched only "current/previous/prior salary" and let the literal phrase
# "salary history" straight through.
SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("date of birth", re.compile(r"\b(date of birth|d\.?o\.?b\.?)\b", re.I)),
    (
        "age",
        re.compile(r"\b(?:i am|i'm)\s+\d{1,2}\b|\bage\s*:\s*\d{1,2}\b|\bborn\s+(?:in|on)\s", re.I),
    ),
    ("ssn", re.compile(r"\b(ssn|social security (?:number|no))\b|\b\d{3}-\d{2}-\d{4}\b", re.I)),
    (
        "salary history",
        re.compile(
            r"\b(salary history|desired salary|(?:current|previous|prior|expected)\s+salary)\b",
            re.I,
        ),
    ),
    (
        "marital status",
        re.compile(r"\bmarital status\b|\bi am (?:married|divorced|single|widowed)\b", re.I),
    ),
    ("religion", re.compile(r"\b(my religion|religious affiliation)\b|\breligion\s*:", re.I)),
    (
        "disability",
        re.compile(r"\b(disability status|disabled veteran|i have a disability)\b", re.I),
    ),
    (
        "race or ethnicity",
        re.compile(
            r"\b(racial background|ethnic background|race or ethnicity)\b|\b(?:race|ethnicity)\s*:",
            re.I,
        ),
    ),
    ("gender", re.compile(r"\b(gender identity|sex assigned)\b|\bgender\s*:", re.I)),
    (
        "street address",
        re.compile(
            r"\b\d{1,5}\s+\w+\s+"
            r"(street|st|avenue|ave|road|rd|drive|dr|boulevard|blvd|lane|ln|way|"
            r"court|ct|circle|cir|place|pl)\b",
            re.I,
        ),
    ),
)


class StoreError(Exception):
    """The only exception type `add_fact` and `load_facts` let escape.

    Both functions cross a filesystem and a parsing boundary: `resolve_inside`
    can raise `OutsideHomeError`, reading and parsing the facts file can raise
    `OSError` or `yaml.YAMLError`, a malformed fact can raise pydantic's
    `ValidationError`, and writing can raise `OSError` again. None of those
    types is declared by this module, so every one of those paths is caught
    and re-raised as `StoreError`, with the original preserved as `__cause__`
    rather than swallowed. `core.checks.derive.DerivationError` is the model
    this follows.
    """


class SensitiveFieldError(StoreError):
    """Raised when a fact would record an attribute callback refuses to store."""


class StoreWriteError(StoreError):
    """The fact store could not be written, so nothing further can be either."""


class DuplicateFactError(StoreError):
    """Raised when a fact identifier already exists."""


def screen_sensitive(text: str, field: str) -> None:
    """Raise `SensitiveFieldError` if `text` matches a denylisted attribute.

    `field` is the dotted/indexed path the text came from (e.g. `"entities[1]"`),
    named in the error so a caller knows which part of the fact to fix.
    """
    for label, pattern in SENSITIVE_PATTERNS:
        if pattern.search(text):
            raise SensitiveFieldError(
                f"refusing to store {label} in {field}: callback does not record this attribute"
            )


def _free_text_fields(fact: Fact) -> Iterator[tuple[str, str]]:
    """Yield every free-text string on `fact` that must be screened, with its field path.

    `Provenance.source` is deliberately excluded: it names where a fact came from
    (a filename or URL), not content the candidate wrote, so screening it would
    reject an import over its own filename rather than over anything sensitive.
    `Dates` is excluded because it never carries free text.
    """
    yield "text", fact.text
    for name in ("organization", "title", "location"):
        value = getattr(fact, name)
        if value is not None:
            yield name, value
    for index, entity in enumerate(fact.entities):
        yield f"entities[{index}]", entity
    for index, derivation in enumerate(fact.derived):
        yield f"derived[{index}].label", derivation.label


class _UniqueKeyLoader(yaml.SafeLoader):
    """`yaml.SafeLoader` that refuses a mapping holding one key twice.

    Plain YAML loading keeps the last of two equal keys, so a fact id stored
    twice would load as one fact with the second body, and the duplicate this
    module promises to refuse would pass unseen.
    """

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        # Scalar keys are compared as written, with their tag: fact ids are
        # plain strings, and a key YAML would read as equal in another spelling
        # (`1` and `0x1`) is not one a fact store holds.
        seen: set[tuple[str, str]] = set()
        for key_node, _ in node.value:
            if isinstance(key_node, yaml.ScalarNode):
                key = (str(key_node.tag), str(key_node.value))
                if key in seen:
                    raise yaml.constructor.ConstructorError(
                        None, None, "found a duplicate key", key_node.start_mark
                    )
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


def load_facts() -> dict[str, Fact]:
    """Load every stored fact, keyed by id. Returns an empty dict if none exist yet.

    Raises `StoreError` -- and only `StoreError` -- for every way this can
    fail: the data home cannot be resolved, the file cannot be read, its
    content is not valid YAML, its top level is not a mapping of id to fact
    body (a plausible-looking value, such as an empty list, is a corrupt
    store, not an empty one, so it is rejected rather than coerced into
    `{}`), or a stored body no longer validates as a `Fact`.
    """
    try:
        path = resolve_inside(FACTS_FILE)
    except OutsideHomeError as exc:
        raise StoreError(f"cannot resolve {FACTS_FILE!r} inside the data home: {exc}") from exc
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise StoreError(f"could not read {path}: {exc}") from exc
    try:
        parsed = load_yaml(text, _UniqueKeyLoader)  # a SafeLoader subclass
    except yaml.YAMLError as exc:
        raise StoreError(
            f"{path} is {yaml_problem(exc)}. Only callback writes this file, so undo the last "
            "change made to it by hand, or fix that line in a text editor"
        ) from exc
    if parsed is None:
        parsed = {}
    elif not isinstance(parsed, dict):
        raise StoreError(
            f"{path} must contain a mapping of fact id to fact body, found {type(parsed).__name__}"
        )
    # `yaml.safe_load` returns `Any`, and `isinstance(parsed, dict)` above only
    # narrows pyright to the parameterless `dict[Unknown, Unknown]` -- the cast
    # is the documented boundary where this module starts trusting the file's
    # shape; `Fact.model_validate` is what actually checks it, just below.
    raw = cast("dict[str, dict[str, object]]", parsed)
    facts: dict[str, Fact] = {}
    for fid, body in raw.items():
        # `body | {"id": fid}` raises a bare `TypeError` when a fact's own
        # body isn't a mapping either (e.g. a bare string under its id) --
        # the top-level check above only establishes that `raw` itself is a
        # mapping, not that every value in it is.
        try:
            facts[fid] = Fact.model_validate(body | {"id": fid})
        except ValidationError as exc:
            raise StoreError(
                f"{path}: fact {fid!r} no longer validates: {fact_validation_problems(exc)}"
            ) from exc
        except TypeError as exc:
            raise StoreError(f"{path}: fact {fid!r} has a body that is not a mapping") from exc
    return facts


# A store error is printed to the terminal, so it may name where a fact is
# broken but never quote what it holds. Pydantic's text quotes each failing
# input, and its error paths include dictionary keys the user wrote (a
# metric's label under `numbers`); only schema field names are kept.
_SCHEMA_FIELDS = frozenset(
    name for model in (Fact, Provenance, Dates, Quantity, Derivation) for name in model.model_fields
)


def fact_validation_problems(exc: ValidationError) -> str:
    def part(p: int | str) -> str:
        return str(p) if isinstance(p, int) or p in _SCHEMA_FIELDS else "<key>"

    return "; ".join(
        f"{'.'.join(part(p) for p in error['loc'])}: {error['msg']}"
        for error in exc.errors(include_input=False, include_url=False)
    )


def facts_sha256() -> str | None:
    """The hash of the fact store as it stands on disk, or None when there is none.

    A report records it, and anything that acts on the report compares it: a
    document that passed is only known to pass against the facts it was judged
    with, and a fact confirmed, replaced or retired since changes them.
    """
    path = resolve_inside(FACTS_FILE)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def load_facts_judged() -> tuple[dict[str, Fact], str | None]:
    """The facts, and the hash a report records for them, taken first.

    Hashed before loading, an edit landing between the two makes the recorded
    hash older than the facts graded, so the report reads as stale and is
    rebuilt. Hashed after, as a report used to be, an edit made while the
    gates ran was recorded as graded.
    """
    judged = facts_sha256()
    return load_facts(), judged


def save_facts(facts: dict[str, Fact]) -> None:
    """Write every fact to disk, keyed by id, in the order they were added.

    That is the order the candidate's resume reads in when the facts were
    drafted from one, and the review shows them in it. A replaced fact keeps
    its place.

    Raises `StoreError` -- and only `StoreError` -- if the data home cannot
    be resolved or the write itself fails.
    """
    try:
        path = resolve_inside(FACTS_FILE)
    except OutsideHomeError as exc:
        raise StoreError(f"cannot resolve {FACTS_FILE!r} inside the data home: {exc}") from exc
    body = {
        fid: fact.model_dump(mode="json", by_alias=True, exclude={"id"})
        for fid, fact in facts.items()
    }
    try:
        write_private(path, yaml.safe_dump(body, sort_keys=False, allow_unicode=True))
    except OSError as exc:
        raise StoreWriteError(f"could not write {path}: {exc}") from exc


def add_fact(fact: Fact, *, replace: bool = False) -> None:
    """Admit `fact` into the store after screening its free text and checking for a duplicate id.

    With `replace`, a stored fact of the same id gives way to `fact` while it
    is still a draft: never confirmed and not retired. A confirmed fact is what
    documents already sent rest on, so it is never rewritten in place.
    """
    for field, value in _free_text_fields(fact):
        screen_sensitive(value, field)
    fact = fact.model_copy(update={"entities": [canonicalize(e) for e in fact.entities]})
    facts = load_facts()
    if fact.id in facts:
        stored = facts[fact.id]
        if not replace:
            raise DuplicateFactError(f"fact {fact.id!r} already exists")
        if stored.was_confirmed() or stored.retired_on is not None:
            state = "retired" if stored.retired_on is not None else "confirmed"
            raise DuplicateFactError(
                f"fact {fact.id!r} is {state} and is not rewritten; retire it with "
                "`callback facts retire` and add the change under a new id"
            )
        if stored.provenance.trust is Trust.WEB:
            # Research about someone else can never be confirmed. A draft
            # taking its id would turn the id into one that can.
            raise DuplicateFactError(
                f"fact {fact.id!r} is research from the web and is not replaced by a "
                "claim; add the claim under a new id"
            )
        unanswered = stored.model_copy(update={"declined_on": None, "captured": fact.captured})
        if stored.declined_on is not None and unanswered == fact:
            raise DuplicateFactError(
                f"fact {fact.id!r} was declined as written; change it before adding it again"
            )
    facts[fact.id] = fact
    save_facts(facts)
