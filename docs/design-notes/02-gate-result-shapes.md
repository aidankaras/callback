# 02 — Why the gates do not share a result type

**Decision.** Each gate returns its own result, and `core/gates.py` turns each one into a `GateOutcome` and folds
them into a `GateReport`. There is no common result type that the gates themselves return.

## Why

The gates find different things. Grounding speaks of a bullet: its findings carry the bullet's number and one of a
fixed set of reasons. The round-trip and hidden-text gates speak of the document: a field a parser couldn't
recover, a reading order that doesn't survive, a glyph in the page's own colour. One type for both needs either a
bullet number of `-1` or reasons that only one gate uses, and looks uniform while it tells the reader less.

What the gates do have in common is needed in one place, where their results become one verdict. So the common shape
lives there.

## What was considered and rejected

- **A shared type in `core/checks/`.** It has to be imported by the gate whose vocabulary it borrows, which makes a
  cycle, and its shape is a guess until something combines several gates.
- **An adapter in each gate.** The same decision, spread over seven files.

## The question a reviewer asks

*Isn't it inconsistent that every gate returns something else?*

The difference is real, and `GateOutcome` is where it ends. A new gate returns what describes its finding best and gets
one adapter in `core/gates.py`.

## Implemented by

- `core/gates.py`: `GateOutcome`, `GateReport` and one adapter for each gate.
- `core/checks/grounding.py`, `roundtrip.py`, `hidden.py`: three gates with results of their own.
