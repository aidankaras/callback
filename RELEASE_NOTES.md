# Release notes

## 0.2.0 (not yet tagged)

The release after 0.1.0. It fixes the defects below, makes the README's worked example a command
anyone can rerun, and adds the first labelled probe set for the grounding gate.

### Fixed

- The ledger refuses to record anything more once it no longer verifies, including when it was
  cut short, emptied or deleted.
- A posting that says "Visa sponsorship is not available", with the negation after the noun, now
  reads as a sponsorship refusal.
- Job platforms are refused by name on any domain, so `glassdoor.co.uk` is refused as well as the
  exact domain, and so is LinkedIn's shortener `lnkd.in`.
- The write guard covers the PowerShell tool, upper- and mixed-case spellings, Windows device paths,
  and `callback delete-all`.
- Three promises in docstrings are now kept by the code: duplicate fact ids are refused, exported
  fields are checked within their own entry, and the MCP `brief` tool refuses a brief that fails
  its checks. The font-check comment is corrected.
- The percent-unit grounding rule has a test.

### Added

- `scripts/demo.py` rebuilds the README's worked example in a temporary data home and exits 1 if
  any verdict or "Fix first" line differs from the README.
- `scripts/demo_svg.py` draws the terminal picture at the top of the README from that output, and
  `tests/test_demo.py` fails if the picture and the output differ.
- `evals/grounding-probes/`: 36 constructed bullets with labels, in two versions, with each
  version's results and `scripts/probe_grounding.py` to rerun them. The labels were written by an
  AI agent and no person has reviewed them; the counts describe the rule's design, not an error
  rate (README, "The grounding probes").
- CI runs the demo, the probe snapshot check and the suite on Python 3.13.
- `CITATION.cff`.

### Changed

- The README opens with what callback is, the worked example and its main limit, the terminal
  picture and the command that reproduces it; a "How it works" section maps the files.
- Three `type: ignore` comments in the discovery redirect handlers and in triage are replaced by
  the types urllib and the verdict actually have.

### Known limits

Unchanged from 0.1.0 and listed in `docs/limitations.md`: the gates do not compare meaning, no gate
has a measured error rate on real resumes, and the write guard reads command text, so it is not a
sandbox.
