# Contributing

Bug reports and small fixes are welcome. For a larger change, open an issue first.

## Set up

You need [uv](https://docs.astral.sh/uv/) and Git. On Windows, Git for Windows brings the `sh` that the write guard
runs in.

```bash
git clone https://github.com/aidankaras/callback
cd callback
uv sync --locked
uv run callback --help
```

To try your copy in Claude Code, start it from another folder: `claude --plugin-dir <path to your copy>`.

## Run the checks

```bash
uv run pytest -q                  # everything; -m "not slow" leaves out the tests that render PDFs
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run python scripts/check.py    # the measured numbers and the example in the README, offline
```

On Windows the tests of one checkout share one temporary folder, so run one test session at a time in a checkout.

CI runs the same on Linux and the tests also on Windows and macOS.

## A change

- [CLAUDE.md](CLAUDE.md) has the rules the code holds to and what tends to go wrong. Read it before you change a check.
- A fix comes with a test that fails without it.
- Test data is made up. Never commit a real resume or anything from one.
- If the example's output changes, run `uv run python scripts/demo_svg.py`, which draws the README's pictures again.
- If a check's verdicts change, `scripts/check.py` and `scripts/probe_grounding.py --check` say which measured numbers
  moved.
- The cases in [`evals/`](evals/README.md) try the skill (`skills/tailor/`) with and without the plugin. They were last
  run before 0.2.0, so run them on the skill as it is before you compare a change with it. They use your Claude plan.
- Commit subjects read `area: imperative summary`, such as `letter: refuse a second greeting`.
