# Release notes

## 0.2.0 (not yet tagged)

How much invented text gets past the grounding check is now measured, and the tool says what it
can't judge. The README leads with both. The release also fixes the defects below.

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

- `evals/invented-text/`: the check scored on 20,330 sentences in which people marked the invented
  parts (RAGTruth's test split), against a plain lookup and word novelty, and on resume bullets
  built from 40 invented facts: what it refuses, what its extra rules save and what they let in. The
  rules were committed before the results.
- `scripts/check.py` compares the measured numbers in both READMEs with the saved data, offline, and
  CI runs it.
- `scripts/demo.py` rebuilds the worked example in a temporary data home and exits 1 if any verdict
  or "Fix first" line differs from the documentation.
- `scripts/demo_svg.py` draws the terminal picture in the README from that output, and
  `tests/test_demo.py` fails if the picture and the output differ.
- `evals/grounding-probes/`: 36 constructed bullets with labels, in two versions, with each
  version's results and `scripts/probe_grounding.py` to rerun them. The labels were written by an
  AI agent and no person has reviewed them; the counts describe the rule's design, not an error
  rate (`evals/grounding-probes/README.md`).
- CI runs the demo, the probe snapshot check and the suite on Python 3.13.
- `CITATION.cff`.

### Changed

- A document no gate objects to is headed "NOTHING FLAGGED", no longer "PASS".
- A grounding pass reads "no unsupported number or name found; meaning not checked" in `callback build`,
  letters, answers, outreach notes and the MCP tools. The build report lists each bullet that got
  through beside the facts it cites.
- The README opens with the measured result. The map of the code and the table of checks moved to
  `docs/how-it-works.md`.
- Three `type: ignore` comments in the discovery redirect handlers and in triage are replaced by
  the types urllib and the verdict actually have.

### Known limits

Unchanged from 0.1.0 and listed in `docs/limitations.md`: the gates do not compare meaning, no gate
has a measured error rate on real resumes, and the write guard reads command text, so it is not a
sandbox.
