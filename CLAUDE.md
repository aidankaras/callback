# Working in this repository

For anyone changing callback, person or agent. [CONTRIBUTING.md](CONTRIBUTING.md) has the setup and the checks to
run; [docs/how-it-works.md](docs/how-it-works.md) has the map of the code.

callback is a Claude Code plugin over a Python package, `core`: checks for a generated resume or cover letter,
run by the `callback` command line. The plugin adds the `tailor` skill (`skills/tailor/`), a write guard
(`hooks/`) and an MCP server (`core/mcp_server.py`) whose tools call the same functions as the command line.

## Rules

A change that breaks one of these is a bug even if every test passes.

1. **No model call in `core`.** What needs judgement belongs in the skill, which runs in the user's own Claude
   session. A verdict from `core` can be checked by running it again.
2. **No PyMuPDF.** It is AGPL and this repository is MIT. PDFs are read with `pdfplumber` and `pypdf`.
3. **`uv` only, with `uv.lock` committed.** CI and the MCP server run with `--locked`.
4. **`pyright` strict without errors, `ruff` for lint and format.** Every stored date and time has a timezone (the
   `DTZ` rules).
5. **User data lives only under `$CALLBACK_HOME`** (default `~/.callback`), folders `0700`, files `0600`. A name becomes
   a path only through `core.paths.resolve_inside`, which refuses to leave that folder. The one exception is
   `callback copy`: on request it writes the finished PDF and its report to a folder of the user's, never over a
   file that exists.
6. **No personal data in the repository.** Every fixture is a made-up person. A real resume never becomes a committed
   file, a screenshot included.
7. **A check never returns a bare bool.** Verdicts are `pass`, `warn` or `fail`, so that "looked at and fine" can't
   be mixed up with "couldn't tell".
8. **No text promises more than the checks do.** They don't compare meaning. `tests/test_public_claims.py` reads
   every page, help text and tool description for wording that says otherwise.
9. **Write comments and docs for someone new to the code.** Say what it does and why, not how it came about.

## What goes wrong here

- **A check that can't fail.** A bound too loose to tell right from wrong, or a hostile fixture that isn't hostile.
  Name the change in the code that a test should catch, make it, and see the test fail (`scripts/mutate.sh`).
  A hostile fixture first asserts that it is one, and a fixture that Typst renders with a warning is refused.
- **A value found in the wrong place.** The PDF check looks for declared values in extracted text. Test every new
  field with the same value standing in a neighbouring entry or inside a longer one.
- **A test that copies the formula it tests.** It can't see the formula change. Assert what comes out.
- **A tolerance without its margin.** Say what would break it ("3.0pt against a line pitch of 5.5pt"), not only its
  size.
- **A number or a reason in a comment that nobody checked.** Work it out again with the function it describes.
- **Silence read as success.** Ask what a check would print if it had never run. Don't pipe a check into `tail` or
  `head` in an `&&` chain: the exit code is then the pager's.
- **"Can't" that rests on something being absent.** Confirming a fact needs a terminal, and `script` supplies a
  fake one. State such a guard as what it is, and try to get round it.

With the plugin loaded, the write guard refuses any shell command that names `facts confirm`, except a search or
`git`. Put such text in a file, for example for `gh pr create --body-file`.
