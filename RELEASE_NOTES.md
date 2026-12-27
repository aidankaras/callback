# Release notes

## 0.2.0 (not yet tagged)

callback installs with one line, takes one trip to the terminal, and puts the finished PDF beside your resume. How much
invented text gets past the check is measured, and the tool says what it can't judge.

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

- Installing from the plugin marketplace, one review that covers all facts, and `callback copy`, which puts the
  finished PDF and a short report in a folder of yours ([install](docs/install.md)).
- "Lines to read again": a separate Claude session reads each line beside its facts and names those whose meaning may
  have changed. It is advice and can miss changes ([measured](evals/meaning/README.md) on made-up lines).
- `callback build --last-passed`, and a tool for it, goes back to the last version of a resume that failed nothing and
  keeps the version it replaces.
- A warning on a resume line in the first person.
- `evals/invented-text/`: the check scored on RAGTruth's test split, sentences by language models in which people
  marked the inventions, against a plain lookup and word novelty, and on resume bullets built from invented facts.
  The marks have a limit: RAGTruth's own miss many inventions, and the later, fuller marks, scored beside them, were
  made with a language model's help and probably still miss some. By either, the check is no better than the plain
  lookup. The rules were committed before the results.
- `scripts/check.py` compares the README's numbers with the saved data, offline, and CI runs it.
- `scripts/demo.py` runs the worked example and exits 1 if it differs from the documentation, and
  `scripts/demo_svg.py` draws the README's recording from its output.
- `evals/grounding-probes/`: constructed bullets with labels, and `scripts/probe_grounding.py` to rerun them. A language
  model wrote the labels and no person has reviewed them, so the counts describe the rule's design, not an error rate.
- CI runs the tests on Windows, macOS and Python 3.13 too, and installs the plugin the way a reader would.
- `CITATION.cff`.

### Changed

- A document no gate objects to is headed "NOTHING FLAGGED", no longer "PASS".
- A grounding pass reads "no unsupported number or name found; meaning not checked" in `callback build`,
  letters, answers, outreach notes and the MCP tools. The build report lists each bullet that got
  through beside the facts it cites.
- The commands for finding postings and tracking applications are under `callback tracker`. The old names still work.
- The map of the code and the table of checks are in `docs/how-it-works.md`.

### Known limits

The gates do not compare meaning, no gate has a measured error rate on real resumes, and the write guard reads command
text, so it is not a sandbox. `docs/limitations.md` has the full list.
