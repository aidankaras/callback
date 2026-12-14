# Grounding probes

36 resume bullets, each with the facts it cites and a label saying whether those facts state what
the bullet claims. `scripts/probe_grounding.py` runs the grounding gate on each and counts where
the gate and the label agree.

| File | What it is |
|---|---|
| `probes-v2.yaml` | the current set: 14 facts and 36 labelled cases |
| `results-v2.csv` | the gate's verdict on each case of `probes-v2.yaml` |
| `probes.yaml` | the first version, kept as committed |
| `results.csv` | the gate's verdict on each case of `probes.yaml`, kept as committed |

## What the counts can and cannot show

The cases probe the rule where it is expected to be weak (meaning, rounding, reused numbers,
lowercase tools, names after a full stop) as well as where it should hold. They are not a sample of
real bullets, so the counts say where the gate is right and wrong by design, not how often it is
wrong in use.

Claude, an AI agent, wrote the cases and labels on 2026-12-13, from the fact text and before
running the gate on this set. No person has reviewed them. 15 of the 36 (n02, n05 to n08, m01 to
m06, t03, t04, a03, d03) restate an earlier hand probe of the gate whose verdicts were already
known; every miss in the first version and its one false fail are among those 15. Which weak spots
appear here, and how many times, was therefore chosen knowing the outcome.

## Why there are two versions

Every fact in a set like this should be one a candidate could confirm. `callback facts check` is
the check a candidate runs on a fact before confirming it: it grounds the fact's own text against
the fact. In `probes.yaml` two facts fail it:

- `offaws` ("Migrated the reporting service off AWS onto on-premises servers") names AWS but does
  not list it in `entities`;
- `churn` ("... shipped it in Q3 2024") names Q3 without listing it, and states 2024, which nothing
  in the fact declares.

Three outcomes in `results.csv` rest on those omissions, not on the gate:

| Case | Bullet | v1 | v2 |
|---|---|---|---|
| t04 | Deployed the reporting service on AWS | caught | missed |
| t06 | Deployed AWS-hosted reporting services | caught | missed |
| d03 | Shipped the churn model in Q3 | false fail | accepted |

The gate never reads "off AWS" as a negation: with AWS in the fact's entities, "on AWS" passes.

`probes-v2.yaml` adds `AWS` to `offaws` and `Q3` to `churn`, and declares 2024 as a number. The
gate reads a bare year as a date only in a date context (after "in", "from" or a month name, or in a
year range), and "Q3 2024" is none of those, so a date range on the fact would not cover it. The
cases and labels are the same in both files, byte for byte. Both results files stay committed and
`--check` verifies both, so the first version can still be reproduced as it was.

| Version | Supported accepted | False fail | Unsupported caught | Missed |
|---|---|---|---|---|
| v1 (`results.csv`) | 12 of 13 | 1 | 15 of 23 | 8 |
| v2 (`results-v2.csv`) | 13 of 13 | 0 | 13 of 23 | 10 |

`tests/test_grounding_probes.py` runs every fact of both versions through `facts check`: the first
version's two facts must fail it (so the test can fail) and every fact of the second must pass.

## Commands

```bash
uv run python scripts/probe_grounding.py            # v2 table; rewrites results-v2.csv
uv run python scripts/probe_grounding.py --set v1   # v1 table; rewrites results.csv
uv run python scripts/probe_grounding.py --check    # exit 1 if either results file is stale
```

`--check` is a snapshot of the gate's verdicts. It fails when a gate change moves an outcome and
passes whatever the labels say, so it is not evidence that the labels are right.
