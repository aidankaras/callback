"""Write down every line and fact the test suite asks the check about, and Python's answers.

    PYTHONPATH=browser-demo CALLBACK_PAIRS=<file> uv run --locked pytest -p record_pairs <tests>

A pytest plugin. The tests' people are made up, and their wordings are the awkward ones: names that
open with a digit, hidden characters, markup. Each distinct question is kept once, with what
`line.py` answers in this Python, for `measure.mjs` to ask again in a browser.
"""

from __future__ import annotations

import dataclasses
import json
import os
import platform
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import line as shared

import core.checks.grounding as grounding
from core.profile.models import Fact

_check_bullet = grounding.check_bullet
_kept: dict[str, dict[str, Any]] = {}
_left_out: Counter[str] = Counter()
_busy = False


def _keep(case: dict[str, Any], facts: Sequence[Fact]) -> None:
    global _busy
    try:
        # A test may build a fact that can't be stored; the page could never be sent it.
        if [Fact.model_validate(f) for f in case["facts"]] != list(facts):
            _left_out["a fact that changes when stored"] += 1
            return
        key = json.dumps(case, sort_keys=True)
        json.dumps(case, ensure_ascii=False).encode("utf-8")
    except (ValueError, TypeError) as exc:
        _left_out[f"not storable: {str(exc)[:300]}"] += 1
        return
    if key in _kept:
        return
    _busy = True
    try:
        _kept[key] = {"case": case, "answer": json.loads(json.dumps(shared.answer(case)))}
    except Exception as exc:
        _left_out[f"no answer here: {str(exc)[:300]}"] += 1
    finally:
        _busy = False


def _stored(facts: Sequence[Fact]) -> list[dict[str, Any]]:
    return [f.model_dump(mode="json", by_alias=True) for f in facts]


def _bullet(text: str, sources: Sequence[Fact], *args: Any, **kwargs: Any) -> Any:
    if not _busy:
        _keep({"text": text, "facts": _stored(sources)}, sources)
    return _check_bullet(text, sources, *args, **kwargs)


grounding.check_bullet = _bullet

from core.receipts import server, view  # noqa: E402  (after the line above, so they take it)

_check = view.check


def _page(built: view.Built, line: int, wording: str) -> dict[str, Any]:
    global _busy
    if not _busy:
        _, bullet = built.doc.statements()[line]
        cited = [built.facts[s] for s in bullet.sources if s in built.facts]
        everything = list(built.facts.values())
        case = {
            "text": wording,
            "facts": _stored(cited),
            "line": line,
            "built": {
                "doc": built.doc.model_dump(mode="json"),
                "facts": _stored(everything),
                "outcomes": [dict(o) for o in built.outcomes],
                "reading": dataclasses.asdict(built.reading) if built.reading else None,
            },
        }
        _keep(case, cited)
        was, _busy = _busy, True
        try:
            return _check(built, line, wording)
        finally:
            _busy = was
    return _check(built, line, wording)


view.check = server.check = _page


def pytest_sessionfinish() -> None:
    pairs = list(_kept.values())
    Path(os.environ["CALLBACK_PAIRS"]).write_text(
        json.dumps({"python": platform.python_version(), "pairs": pairs}), encoding="utf-8"
    )
    asked = sum("built" in p["case"] for p in pairs)
    print(f"\n{len(pairs)} pairs, {asked} as the receipts page asks; left out: {dict(_left_out)}")
