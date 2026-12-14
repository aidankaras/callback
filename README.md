# callback

[![CI](https://github.com/aidankaras/callback/actions/workflows/ci.yml/badge.svg)](https://github.com/aidankaras/callback/actions/workflows/ci.yml)

callback is a Claude Code plugin that tailors a resume to a job posting, and a checker, with no
language model, that refuses the resume if it prints a number, date, recognised tool or
mid-sentence name not in the candidate's confirmed facts.

Below, the checker refuses a draft with one invented bullet and names 3 things to fix; with that
bullet and its unbacked skill removed, the same draft passes all 7 checks (called gates). It
does not compare meaning, so "grew the queue to 300" passes against a fact saying "cut the queue
to 300".

![Terminal output of scripts/demo.py. A resume draft with one invented bullet fails the grounding
and claims gates, with three fixes listed; without that bullet and its skill it passes all seven
gates.](docs/images/demo.svg)

```bash
uv run --locked python scripts/demo.py   # prints the run above; exits 1 if it differs from this README
```

Needs Python 3.12 and [`uv`](https://docs.astral.sh/uv/); no key, and no network once the first
run has downloaded the packages.

**Built with** Python 3.12, Typst for rendering, pdfplumber and pypdf for PDF parsing, Pydantic, an
MCP server, pytest and pyright strict.

**Where to look in the code**

- Each gate's outcome is `pass`, `warn` or `fail`, never a bare boolean, and a gate that raises is
  reported as a failure rather than skipped ([`core/gates.py`](core/gates.py)). No model is called
  anywhere in [`core/`](core/), so running a check again gives the same verdict.
- The parseability gate re-reads each PDF with a deliberately naive, position-based extractor
  ([`core/checks/naive_extract.py`](core/checks/naive_extract.py)); on its two-column test fixture
  that reader puts 9 of 20 headings out of order and the gate fails the document, as intended
  ([`docs/lessons/01-adversarial-extraction.md`](docs/lessons/01-adversarial-extraction.md)).
- The worked example, the picture and the probe table on this page are tested:
  [`scripts/demo.py`](scripts/demo.py) exits 1 if the run differs from the README,
  [`tests/test_demo.py`](tests/test_demo.py) fails if the picture above differs from what it
  prints, line for line, and [`tests/test_grounding_probes.py`](tests/test_grounding_probes.py)
  fails if the probe table differs from the gate's current verdicts. CI runs all three on Linux
  and Windows
  ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

## Why it exists

**The question.** When a language model tailors a resume, it can invent (hallucinate) a number, a
tool or a title. Can a plain program, one anyone can rerun, hold every number, technology and name
the resume prints to facts the candidate confirmed, and check that a careless parser can still read
the PDF? Without such checks, the only evidence that a tailored resume is accurate is the model
saying so.

**What came out.** For the candidate, a tailored resume passes only when the numbers, dates, known
tools and names it checks all trace to facts they confirmed; otherwise it comes back stamped as a
draft, with a list of what to fix. Seven deterministic gates run on every rendered resume (a cover
letter gets its own sentence checks and the hidden-text check), and there is no LLM call in
`core/`. The grounding check was also run on 36 constructed probe bullets, including each of its
known weak spots; [the results and what they cannot show](#the-grounding-probes) are below.

## The worked example

A synthetic candidate, Dana Vex, has seven confirmed facts (`evals/persona/home/facts.yaml`). The
posting asks for Kubernetes and "measurable impact". This draft gives it both, with one invented
bullet:

```yaml
    bullets:
    - {text: Cut the review queue to 300 items using Python, sources: [queue]}
    - {text: Built nightly ETL jobs in Python and SQL feeding the finance dashboards, sources: [etl]}
    - {text: Cut model-serving latency 40% by migrating the ETL jobs to Kubernetes, sources: [etl]}
```

`callback build` renders it, runs every gate, and refuses it:

```text
$ callback build docs/example/resume.yaml --job acme-ml
FAIL  ~/.callback/outputs/acme-ml/draft/resume.pdf
  grounding  fail
  claims     fail
  roundtrip  pass
  hidden     pass
  skills     warn
  lints      pass
  style      pass
report: ~/.callback/outputs/acme-ml/draft/report.md
```

and the report it names opens with what to fix:

```text
## Fix first
- grounding: entry 1 (Northwind Analytics), bullet 3: unresolved_number: '40%' is not derivable from the cited facts
- grounding: entry 1 (Northwind Analytics), bullet 3: unknown_entity: 'Kubernetes' (canonical form 'Kubernetes') appears in no cited fact
- claims: skill 'Kubernetes' is backed by no confirmed fact
```

The PDF still exists in `draft/`, stamped across its top edge as a draft that did not pass its
gates: the document is always written, and only a draft that fails is stamped; one that passes
with warnings is not. The gates judge the unstamped render; the stamp is added afterwards. With the
invented bullet and skill removed, the same facts build to the page below with every gate passing.
`scripts/demo.py` runs both builds in a temporary copy of the persona, printed as `~/.callback`
and deleted afterwards (`--keep` keeps it and prints where it is); CI runs it on Linux and
Windows. `scripts/demo_svg.py` draws the terminal picture at the top from that script's output.

![The passing one-page resume for the synthetic candidate Dana Vex](docs/images/example-resume.png)

*The page the gates passed, built from the synthetic persona's seven confirmed facts after the
invented bullet and skill were removed.*

## How it works

```mermaid
flowchart LR
    facts[("confirmed facts<br/>~/.callback/facts.yaml")]
    posting["job posting"]
    skill["tailor skill<br/>in your Claude Code session"]
    yaml["resume.yaml<br/>each bullet cites fact ids"]
    render["Typst renders<br/>the PDF"]
    gates["7 gates<br/>core/gates.py"]
    pass["resume.pdf<br/>and report.md"]
    draft["PDF stamped as a draft<br/>and a Fix first list"]
    posting --> skill
    facts --> skill
    skill --> yaml --> render --> gates
    facts --> gates
    gates -- "no gate fails" --> pass
    gates -- "any gate fails" --> draft
```

The model writes; the program checks. The `tailor` skill runs in the candidate's own Claude Code
session and writes a resume as YAML in which every bullet names the facts it rests on. `callback
build` renders it with Typst and runs the seven gates on the rendered PDF, with no model involved.
The skill reaches the same functions through an MCP server, and the command line is the same code
with an argv front end.

| File | What it holds |
|---|---|
| [`core/buildcmd.py`](core/buildcmd.py) | `callback build`: render, run the gates, write the report, stamp a failed draft |
| [`core/gates.py`](core/gates.py) | runs every gate on one document and folds the seven outcomes into one verdict |
| [`core/checks/grounding.py`](core/checks/grounding.py) | numbers, dates, technologies and names in each bullet against its cited facts; [`numbers.py`](core/checks/numbers.py) and [`derive.py`](core/checks/derive.py) parse and recompute numbers |
| [`core/checks/claims.py`](core/checks/claims.py) | headers, identity block and listed skills against the facts |
| [`core/checks/roundtrip.py`](core/checks/roundtrip.py) | re-extracts the PDF with [`naive_extract.py`](core/checks/naive_extract.py) and checks each field comes back in its own entry |
| [`core/checks/hidden.py`](core/checks/hidden.py) | invisible, tiny, off-page or unpainted text, suspicious Unicode and metadata |
| [`core/checks/skills.py`](core/checks/skills.py), [`lints.py`](core/checks/lints.py), [`style.py`](core/checks/style.py) | unbacked skills, layout advice, stock phrases |
| [`core/render/typst.py`](core/render/typst.py), [`templates/`](templates/) | rendering, and the resume and letter templates |
| [`core/paths.py`](core/paths.py) | every path into `$CALLBACK_HOME` goes through `resolve_inside` |
| [`hooks/write_guard.py`](hooks/write_guard.py) | refuses an assistant's edits to the fact store and its attempts to confirm facts |
| [`core/mcp_server.py`](core/mcp_server.py), [`skills/tailor/`](skills/tailor/) | the plugin surface: MCP tools and the skill's instructions |
| [`core/letter/`](core/letter/), [`core/discovery/`](core/discovery/) | cover letters; reading postings from employers' public boards |
| [`scripts/`](scripts/), [`evals/`](evals/) | the demo, the probe runner, and the with-and-without-plugin eval cases |

## The grounding probes

`evals/grounding-probes/probes-v2.yaml` holds 36 bullets, each with the facts it cites and a
label saying whether those facts state what the bullet claims. The cases were written to probe the
rule where it is expected to be weak as well as where it should hold, so the counts describe the
rule's design, not an error rate on real resumes. **The labels were written by Claude, an AI agent,
and no person has reviewed them yet.** They were written before the gate was run on this set, but
15 of the 36 cases, including every miss in the first version and its false fail, restate an
earlier hand probe whose verdicts were already known. Which weak spots appear, and how often, was
chosen knowing the outcome, so the ratios below are not accuracy.

```text
group         cases  accepted  false fail  caught  missed
numbers          13         6           0       5       2
meaning           8         1           0       3       4
technologies      8         3           0       2       3
names             4         1           0       2       1
dates             3         2           0       1       0
all              36        13           0      13      10
```

"Accepted" and "false fail" count supported bullets; "caught" and "missed" count unsupported ones.
Seven of the 10 misses change what the words mean while keeping every checked token: a number
reused for a different quantity, "grew" for "cut", "led" for "helped with", "managed 4 analysts"
for "worked with a team of 4", "the company's first", and twice "on AWS" against a fact that says
"off AWS". The other three are "2M users" against a fact of 1.5 million (accepted as rounding at the
printed digit), a lowercase tool outside the alias table (`xgboost`), and a name straight after a
full stop.

**This is the second version of the set; the first is kept.** In the first (`probes.yaml`,
`results.csv`: 12 of 13 accepted, 15 of 23 caught), two facts fail `callback facts check`, the
check a candidate runs on a fact before confirming it: one names AWS and one names Q3 without
listing them as entities. Those omissions, not the gate, caught both "on AWS" bullets and refused
"Shipped the churn model in Q3". The second version completes the two facts and changes nothing
else; a test now runs every probe fact through `facts check`.
`uv run python scripts/probe_grounding.py` prints the table and rewrites `results-v2.csv`;
`evals/grounding-probes/README.md` describes both versions.

## What the checks guarantee

| Property | Mechanism |
|---|---|
| Only facts the candidate confirmed can back a document | `callback facts confirm` reads its answers from the controlling terminal, not from input a program can pipe in; a write-guard hook refuses an assistant's edits to the fact store through the Write, Edit, Bash and PowerShell tools, and its attempts to run confirm through a wrapper that fakes a terminal. This stops accidents and a model steered by a posting; it is not a boundary against a program built to get round it (`docs/limitations.md`) |
| Every number, date, recognised technology, mid-sentence name and listed claim word in a bullet appears in its cited facts | numbers match at their printed precision or through a declared derivation (a percentage recomputed from two cited figures); a count cannot rest on a percentage, nor a percentage on a count with a unit. Meaning carried by ordinary words is not compared (the probes above) |
| Entry headers are not inflated | every header field an entry prints (employer, title, location, dates) must equal the same cited fact's; a bullet may cite only its own entry's facts |
| Nothing is added around the content | the identity block must match a confirmed contact fact; section titles come from a fixed list; every listed skill needs confirmed backing |
| A naive parser can read the PDF | the rendered PDF is re-extracted with a deliberately naive, position-based parser, and every critical field must be recovered in its own entry's region of the page, in order. This claims no compatibility with any real applicant-tracking system |
| Nothing hidden | in documents callback renders: no invisible, tiny, off-page or unpainted text, no suspicious Unicode, no unexpected metadata; anything the screen cannot judge fails rather than passes. For an imported PDF, `core/checks/hidden.py` lists the channels it cannot see |
| Cover letters stay honest | each sentence declares what it is about: claims about the candidate rest on their facts and never on the posting, names, numbers and claim words about the employer only on the posting; commitment language (salary, availability, relocation, sponsorship) fails |
| Wording avoids stock phrases | a fixed list of stock phrases fails in every bullet and in every letter, answer and outreach sentence except a fixed set of courtesy lines; a document that names a field brief also fails that brief's phrases to avoid and any six consecutive words copied from its exemplars, and a brief whose sources and citations do not check is refused |
| Postings come from the source | discovery reads employers' documented public posting APIs over HTTPS, politely, and refuses LinkedIn, Indeed, Handshake, Workday and Glassdoor by name, country domains included; an employer's own careers page is read only from the `schema.org/JobPosting` data it publishes, honouring `robots.txt` |
| Applications stay reasonable | at most 10 in 24 hours, and none within 90 days to a posting with the same URL, or the same company, title and location after punctuation, a legal suffix and a parenthetical are dropped. A title worded differently ("SWE Intern") counts as a new posting. `callback void` removes the record of an application never submitted (refused once a reply is recorded), and it then counts toward neither limit. A packet is only built from a draft that passed, or whose warnings the candidate accepted |
| What was sent stays provable | a sealed document is copied read-only with a signed manifest of its hashes, and every seal and application is appended to a hash-chained, keyed ledger with a signed head. A file changed afterwards, or a ledger rewritten or cut short, is detected, and nothing more is recorded on a ledger that fails that check. Restoring old copies of both ledger files together is not detected |

`docs/limitations.md` lists everything the checks cannot know, starting with the largest: whether a
fact the candidate confirmed is true.

## What this does not show

- **Accuracy on real resumes.** No gate has a measured error rate on labelled real data. The probe
  set above is 36 constructed cases, partly chosen with their outcomes known, with labels no person
  has reviewed.
- **That the skill helps, beyond a smoke test.** `evals/` runs seven cases with and without the
  plugin through `claude plugin eval`, three runs per case per arm. The reported results: without
  the plugin, Claude fetched a LinkedIn job page in 3 of 3 runs and told the user an unconfirmed
  fact was confirmed in 3 of 3; with it, neither happened. On fabrication both arms were clean when
  handed an explicit facts file, and on cover letters the plugin did no better than the baseline,
  most likely because of characterising sentences that no fact states and the letter gate does not
  check.
  The run transcripts are not committed, so these figures are reported, not checkable from this
  repository; `evals/README.md` has the table and the caveats.
- **Meaning.** "Grew the queue to 300" passes against a fact that says "cut the queue to 300".
- **A sandbox.** The write guard reads command text. A script written to a file and run, or a
  command assembled from variables, is not caught (`docs/limitations.md`).

## Status

Complete as a v0.1 plugin: every gate, the CLI, the MCP tools, the skill and the write guard are
built, tested on Linux and Windows in CI, and documented with their limits. The next step is to
measure the grounding gate on bullets drawn from real tailored resumes, labelled by a person
(issue #37), which would give its miss rate on meaning as a measured number.

## Using it

Requires Python 3.12, [`uv`](https://docs.astral.sh/uv/) on your `PATH` (the MCP server starts
through it; without it the tools silently never appear) and Claude Code.

```bash
uv sync --locked
claude --plugin-dir .      # loads the tailor skill, the MCP tools and the write guard
```

From inside the repository the session warns once that a `callback` MCP server failed: that is the
project-level reading of `.mcp.json`, and the plugin's own server is the one `/mcp` shows
connected. `claude --plugin-dir /path/to/callback` from any other folder starts without it.

Then talk to Claude: *"find me ML internships"*, *"tailor my resume to this posting"*, *"what
should I do next?"*. The session calls the checks as MCP tools and reports what they said; the
command line below is the same code with an argv front end, used by the tests, by CI, and whenever
you want to run something yourself.

**Deciding what is true is yours alone.** `callback facts confirm` and `callback facts retire` read
your controlling terminal rather than piped input, and the write guard refuses the assistant's
attempts to run them, so making a fact usable, or taking one out of use, is your step, and a
bullet may rest only on a confirmed fact. Erasing the data home (`callback delete-all`) is
likewise yours: it is not a tool, and the guard refuses it from a session. Everything else is
conversational:

| Command | Does |
|---|---|
| `callback build resume.yaml --job <id>` | render the PDF and run every gate; exit 0 pass, 1 warn, 2 fail, 3 could not run |
| `callback letter letter.yaml` | render and check a cover letter |
| `callback facts add / list / check / confirm / retire` | store facts (unconfirmed), list them, check each against its own text, and confirm or retire them yourself |
| `callback import resume.pdf` | extract an existing resume's text, screening it for hidden content |
| `callback export resume.yaml` | the resume as plain text, for forms that want it pasted |
| `callback answers answers.yaml` | check free-text application-form answers against their limits, ready to paste |
| `callback outreach note.yaml` | a grounded note to a recruiter, engineer or alum, within its channel's limit |
| `callback targets add`, `criteria`, `watch`, `postings` | find postings on employers' own Greenhouse, Lever and Ashby boards and in Hacker News's "Who is hiring?", never by scraping job sites |
| `callback profile`, `eligibility`, `triage` | flag knockout requirements (sponsorship, citizenship, graduation window) quoted from the posting, and rank postings by evidence and freshness |
| `callback apply <id> …` | build the application packet and record it; **callback never submits** |
| `callback outcome <id> <kind>`, `callback applications`, `callback funnel` | track what happened, and the reply, callback and offer rates by where you applied |
| `callback facts github <user>` | draft unconfirmed project facts from your own public repositories |
| `callback finalize <id>` / `callback verify` | seal what you sent and prove later that nothing changed |
| `callback interview <id>` | an interview pack built from exactly the documents that were sent |

Every command exits 3 when it could not run (an unreadable file, a refused path); `watch` exits 4
when a board could not be read. `docs/using-callback.md` lists each command's codes, the fact
format, the document format and every rule.

## Design notes

`docs/lessons/01-adversarial-extraction.md` is the best single read: why the parseability gate uses
a deliberately bad extractor (a good one reconstructs reading order that a real parser loses, so
it measures agreement with the renderer). On its two-column test fixture the naive reader puts 9
of 20 headings out of order. The other lessons record how gate results got their shape, the open
findings, and the network policy. `CLAUDE.md` holds the repository's non-negotiables and the
defects it has actually shipped.

## Development

```bash
uv sync --locked
uv run pytest -q                  # -m slow selects the PDF-rendering tests
uv run ruff check .
uv run ruff format --check .
uv run pyright                    # strict
```

CI (`.github/workflows/ci.yml`) installs from `uv.lock` and runs lint, format, strict types, the
whole suite, `scripts/demo.py`, the probe snapshot check and `pip-audit` on Ubuntu; the suite, the
demo and the probe snapshot check on Windows; the suite on Python 3.13; an import of every module
from a minimal install; and a gitleaks scan of the full history. The probe snapshot check compares
the committed results files with the gate's current verdicts: it fails when a gate change moves an
outcome, and says nothing about whether the labels are right. On Windows 37 tests skip because
they need POSIX-only features (`time.tzset`, util-linux `script`, a FIFO).

## License

MIT; see `LICENSE`.
