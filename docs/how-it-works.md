# How callback works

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

## Lines to read again

The program can't see "helped build" turned into "built". Claude often can, so before the PDF is handed over the
skill has a fresh subagent, one that hasn't seen the conversation, read every line beside its facts and name
the ones whose meaning may have changed. The report lists them under "Lines to read again", each with the words
of the fact and of the line, apart from what the program checked. It is advice: no verdict or exit code depends on it, and
an empty list proves nothing.

The program still calls no model. It writes the text the subagent gets, from
[`evals/meaning/prompt.md`](../evals/meaning/prompt.md), and reads the answer: an entry counts only in the form asked for,
when it names a line there is and quotes words that stand in that line and in its fact. What doesn't is counted and
the report says so. The model's own remarks are left out of the report. What is asked has an id, and an answer
is taken only with the id of this version of the resume, so one to an earlier version is refused even if this one has
been asked about since. The id shows which text Claude says it had answered; the program can't see what the subagent was
really given. If the step didn't run, the report says that. The prompt comes with the plugin and the repository, not
with the Python package alone, which has no `read-again` step.

It was measured on made-up bullets about many kinds of work, nearly half of them changed on purpose, with Claude Sonnet
5.6 and Opus 5.6. The first sets had mostly facts written as full sentences. The last one, 40 lines that tell the
person's part as the whole, was also asked over facts written as resume fragments, as callback mostly keeps them. In
every set both models named nearly all the changes and flagged few faithful lines. The changes were clear ones; real
ones are often subtler. The numbers, a failed first round included, are in
[`evals/meaning/`](../evals/meaning/README.md).

| File | What it holds |
|---|---|
| [`core/buildcmd.py`](../core/buildcmd.py) | `callback build`: render, run the gates, write the report, stamp a failed draft |
| [`core/gates.py`](../core/gates.py) | runs every gate on one document and folds the seven outcomes into one verdict |
| [`core/checks/grounding.py`](../core/checks/grounding.py) | numbers, dates, technologies and names in each bullet against its cited facts; [`numbers.py`](../core/checks/numbers.py) and [`derive.py`](../core/checks/derive.py) parse and recompute numbers |
| [`core/checks/claims.py`](../core/checks/claims.py) | headers, summary, identity block and listed skills against the facts |
| [`core/checks/roundtrip.py`](../core/checks/roundtrip.py) | re-extracts the PDF with [`naive_extract.py`](../core/checks/naive_extract.py) and checks each field comes back in its own entry |
| [`core/checks/hidden.py`](../core/checks/hidden.py) | invisible, tiny, off-page or unpainted text, suspicious Unicode and metadata |
| [`core/checks/skills.py`](../core/checks/skills.py), [`lints.py`](../core/checks/lints.py), [`style.py`](../core/checks/style.py) | unbacked skills, layout advice, stock phrases |
| [`core/meaning.py`](../core/meaning.py) | "Lines to read again": writes what a fresh Claude session is asked, and reads its answer |
| [`core/render/typst.py`](../core/render/typst.py), [`templates/`](../templates/) | rendering, and the resume and letter templates |
| [`core/paths.py`](../core/paths.py) | every path into `$CALLBACK_HOME` goes through `resolve_inside` |
| [`hooks/write_guard.py`](../hooks/write_guard.py) | refuses an assistant's edits to the fact store and its attempts to confirm facts |
| [`core/mcp_server.py`](../core/mcp_server.py), [`skills/tailor/`](../skills/tailor/) | the plugin surface: MCP tools and the skill's instructions |
| [`core/letter/`](../core/letter/), [`core/discovery/`](../core/discovery/) | cover letters; reading postings from employers' public boards |
| [`core/receipts/`](../core/receipts/), [`browser-demo/`](../browser-demo/) | the [receipts page](receipts.md), and the same page [with nothing installed](browser-demo.md) |
| [`scripts/`](../scripts/), [`evals/`](../evals/) | the check command, the demo, the probe runner, the measurement and the with-and-without-plugin eval cases |

## What each check looks at

| Property | Mechanism |
|---|---|
| Only facts the candidate confirmed can back a document | `callback facts confirm` reads its answers from the controlling terminal, not from input a program can pipe in; a write-guard hook refuses an assistant's edits to the fact store through the Write, Edit, Bash and PowerShell tools, and its attempts to run confirm through a wrapper that fakes a terminal. This stops accidents and a model steered by a posting; it is not a boundary against a program built to get round it (`docs/limitations.md`) |
| Every number, date, recognised technology, mid-sentence name and listed claim word in a bullet appears in its cited facts | numbers are read in digits and in words ("twenty-five", "a third", "fivefold"; [what is read and what isn't](../evals/number-forms/README.md)) and match at their printed precision, within 0.5%, or through a derivation the fact declares (a percentage recomputed from two of its figures; without that declaration it is refused); a count cannot rest on a percentage, nor a percentage on a count with a unit. Meaning is not compared: the [README](../README.md) says how much gets through |
| Entry headers match a fact | every header field an entry prints (employer, title, location, dates) must equal the same cited fact's; a bullet may cite only its own entry's facts |
| Nothing is added around the content | the identity block must match a confirmed contact fact; section titles come from a fixed list; every listed skill needs confirmed backing |
| A naive parser can read the PDF | the rendered PDF is re-extracted with a deliberately naive, position-based parser, and every critical field must be recovered in its own entry's region of the page, in order. This claims no compatibility with any real applicant-tracking system |
| Nothing hidden | in documents callback renders: no invisible, tiny, off-page or unpainted text, no suspicious Unicode, no unexpected metadata; anything the screen cannot judge fails rather than passes. For an imported PDF, `core/checks/hidden.py` lists the channels it cannot see |
| Each cover-letter sentence says what it rests on | each sentence declares what it is about: claims about the candidate rest on their facts and never on the posting, names, numbers and claim words about the employer only on the posting; commitment language (salary, availability, relocation, sponsorship) fails |
| Wording avoids stock phrases | a fixed list of stock phrases fails in every bullet and in every letter, answer and outreach sentence except a fixed set of courtesy lines; a document that names a field brief also fails that brief's phrases to avoid and any six consecutive words copied from its exemplars, and a brief whose sources and citations do not check is refused |
| Postings come from the source | discovery reads employers' documented public posting APIs over HTTPS, politely, and refuses LinkedIn, Indeed, Handshake, Workday and Glassdoor by name, country domains included; an employer's own careers page is read only from the `schema.org/JobPosting` data it publishes, honouring `robots.txt` |
| Applications stay reasonable | at most 10 in 24 hours, and none within 90 days to a posting with the same URL, or the same company, title and location after punctuation, a legal suffix and a parenthetical are dropped. A title worded differently ("SWE Intern") counts as a new posting. `callback void` removes the record of an application never submitted (refused once a reply is recorded), and it then counts toward neither limit. A packet is only built from a draft that passed, or whose warnings the candidate accepted |
| A later change to what was sent shows | a sealed document is copied read-only with a signed manifest of its hashes, and every seal and application is appended to a hash-chained, keyed ledger with a signed head. A file changed afterwards, or a ledger rewritten or cut short, is detected, and nothing more is recorded on a ledger that fails that check. Restoring old copies of both ledger files together is not detected |

## The worked example

A made-up person, Dana Vex, has confirmed the facts in [`docs/example/facts.yaml`](example/facts.yaml). The
[posting](example/posting.md) asks for Kubernetes and "measurable impact". This draft gives it both, with one invented
bullet, the third:

```yaml
    bullets:
    - {text: "Migrated 14 reporting jobs from cron to Airflow", sources: [airflow]}
    - {text: Cut the review queue to 300 items using Python, sources: [queue]}
    - {text: Cut reporting costs 40% by moving the jobs to Kubernetes, sources: [airflow]}
```

`callback build` renders it ([the whole file](example/resume.yaml)), runs every gate, and refuses it:

```text
$ callback build resume.yaml --job acme-ml
FAIL  ~/.callback/outputs/acme-ml/draft/resume.pdf
  grounding  fail
  claims     fail
  roundtrip  pass
  hidden     pass
  skills     warn
  lints      pass
  style      pass
report: ~/.callback/outputs/acme-ml/draft/report.md
NOT READY.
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
with warnings is not. The gates judge the unstamped render; the stamp is added afterwards.

With the invented bullet and skill removed, nothing is flagged. The first bullet still says more than its fact, "Helped
with the migration of 14 reporting jobs from cron to Airflow, moving 5 of them myself", and no gate can see
that. The second reader can. Its answer here is a real one from Claude Opus 5.6, saved in
[`docs/example/read-again.json`](example/read-again.json):

```text
LINES TO READ AGAIN
Claude Opus read each line beside its fact.
These may say something else than the fact does. The list can be wrong, and it can
miss changes:
  - Northwind Analytics, line 1: who did the work, or how large your part was
```

Not every model sees this. Asked 12 times about the six lines of this resume, Opus 5.6 named the bullet every time and
Sonnet 5.6 3 times ([the answers](../evals/meaning/partial/repeat/)). In an earlier set of tries on the same lines, Opus
named it in 10 of 10 and Sonnet in 2 of 11 ([those answers](example/read-again-tries.json)). So the skill asks for Opus,
and the report names the model.

With the bullet put back to what the fact says, the facts build to this page:

![The finished one-page resume of the made-up Dana Vex](images/example-resume.png)

`scripts/demo.py` runs all of this in a temporary folder, printed as `~/.callback` and deleted afterwards (`--keep` keeps
it and prints where it is). CI runs it on Linux, Windows and macOS. `scripts/demo_svg.py` draws the recording in the README
and the page above from that run.

## Design notes

`docs/design-notes/01-adversarial-extraction.md` is the best single read: why the parseability gate uses
a deliberately bad extractor (a good one reconstructs reading order that a real parser loses, so
it measures agreement with the renderer). On its two-column test fixture the naive reader puts 9
of 20 headings out of order. The other notes say why each gate has its own result type, what is found and
not yet fixed, and what callback may fetch. [`CLAUDE.md`](../CLAUDE.md) has the rules the code holds to.
