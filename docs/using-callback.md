# Using callback

callback turns confirmed facts about you into a resume for one job posting,
and checks the result with deterministic gates. A report is produced by
re-running code, not by a model grading its own work.

## Install

[install.md](install.md) has the line to type and what each message means. Working on
callback itself, start a session with a checkout instead: `claude --plugin-dir /path/to/callback`,
from the folder you work in. (From inside the checkout the session also reads `.mcp.json` as that
project's own, where `${CLAUDE_PLUGIN_ROOT}` is unset, and warns that a `callback` server failed. The
plugin's copy of the server is unaffected.)

Then ask Claude to tailor your resume to a posting. The skill runs the commands
below for you, except `facts confirm`, `facts retire` and `notes activate`,
which only you can run.

## The commands

These are all a resume or a cover letter needs. Everything else callback does, finding postings and
keeping track of applications, is under `callback tracker` and in [tracker.md](tracker.md).

| Command | What it does | Exit codes |
|---|---|---|
| `callback import <resume.pdf>` | Extracts the text of an existing PDF into `inbox/`, after screening it for hidden text, and remembers its folder for `callback copy` | 0 clean, 3 unreadable, 4 hidden content found or a page could not be screened |
| `callback facts add [--replace] <file.yaml>` | Adds facts, all unconfirmed. Each fact is accepted or refused on its own, and one that arrives already confirmed is refused. `--replace` lets a fact replace a stored draft of the same id, never a confirmed or retired one. Each fact added is then checked: what a build would refuse about it as drafted (a project with no name, a detail filed under nothing), what a bullet quoting it would fail on, and which header fields it leaves out. The last line printed is the one you paste to review them | 0, 1 if any fact was refused, 3 unreadable file |
| `callback facts list [--unconfirmed]` | Lists stored facts, each marked `confirmed`, `UNCONFIRMED`, `declined` or `retired`; `--unconfirmed` keeps the ones still waiting for your answer | 0 |
| `callback facts check [ids...]` | Grounds each fact's text against the fact itself and its parent, as a build grounds a bullet that quotes it, and prints what would fail. With no ids: every detail and project fact in use or waiting for your answer. It says how many facts it checked, and names any fact you asked about that it does not check, with the reason | 0 nothing found, 1 findings, 3 unknown id |
| `callback facts github <user>` | Drafts an unconfirmed `project` fact (description as text; name and primary language as entities) for each of your own public, described, non-fork repositories, to `inbox/github-<user>.yaml`. Nothing reaches the store until you `facts add` the file | 0, 1 nothing drafted, 3 |
| `callback facts confirm [--include-declined] [ids...]` | Shows you your facts as a resume reads: contact details, then each job, degree or project with its lines, then skills. One answer covers a part: `y` if all of it is right, or the numbers of the lines that are wrong. Everything a fact could back is on the screen: its text, figures, dates, header and the names it lists as used. A fact you call wrong is marked declined and not offered again unless you name it or pass `--include-declined` | 0, 3 if not run from a terminal or an id is unknown, web-sourced or retired |
| `callback facts retire <ids...>` | Asks you whether each named fact should go out of use. A retired fact backs nothing from then on and stays in the store, since documents already sent cite it | 0, 3 if not run from a terminal or an id is unknown |
| `callback profile [--pages N] …` | How many pages your resume may run to (1 unless set). Its other settings are what a posting is judged against: see [tracker.md](tracker.md) | 0, 3 |
| `callback build <resume.yaml> --job <id>` | Renders the PDF and runs every gate, writing to `outputs/<id>/draft/`. With `--last-passed` in place of the file, it builds the last version that failed nothing and puts it back as the draft; a draft that a build replaces with another file is kept as `outputs/<id>/replaced.yaml` (then `replaced-2.yaml`), and the command says so | 0 pass, 1 warn, 2 fail, 3 could not build |
| `callback copy <id> [--to <folder>]` | Puts the finished PDF, with a short report, in the folder the imported resume is in, or the one you name. The report opens with whether it is ready to read and what to look at, in the words `callback build` ends with, then lists the lines Claude would read again, then sets each heading and line beside its fact. A file that exists is never replaced: the copy gets a number | 0, 3 if the draft failed a gate or changed since, or the folder is unknown |
| `callback read-again <id> [--answer <file> --asked-id <id> --model <model>]` | The skill's step before the copy. Prints every line of a built resume with its facts, for a fresh Claude session to read; with `--answer`, takes what that session said, and `--asked-id` is the id printed with the text it answers, and `--model` the model that answered, which the report names. The report then lists it as "Lines to read again". It changes no verdict | 0, 3 if the draft failed a gate or changed since, or the answer is about another version |
| `callback letter <letter.yaml>` | Renders a cover letter and checks it against your facts and the saved posting | 0 pass, 2 fail, 3 could not run |
| `callback export <resume.yaml>` | Prints the resume as plain text for forms that want it pasted, and checks every critical field survived | 0, 2 if a field was lost, 3 unreadable document |
| `callback delete-all` | Removes every file under the data home: facts, postings, drafts, packets, sealed documents, the ledger and the signing key. There is no undo and no question asked. It is not an MCP tool, and the write guard refuses it from a session's shell; like the rest of the guard, that stops an accident, not a program written to get round it | 0 |
| `callback init` | Creates the data home (`$CALLBACK_HOME`, default `~/.callback`) with private permissions; every other command does this for itself | 0 |

When a command cannot run it exits 3 and says what happened and what to do next.

Everything lives under `$CALLBACK_HOME` (default `~/.callback`). Directories there
are `0700` and files `0600`. The one exception is `callback copy`, which writes the
finished resume and its report to a folder of yours, as ordinary files.
[privacy.md](privacy.md) says what each file holds, what Claude sees and how to delete it all.

To review your facts, open a terminal (PowerShell or any other shell) and paste the
line `facts add` printed. It looks like this, with the folder callback is
installed in:

```
uv run --locked --no-dev --project "$HOME/path to/callback" callback facts confirm
```

## Facts

A fact is one thing that is true about you, stated once:

```yaml
- id: contact
  kind: links
  text: Dana Vex, dana@example.com, github.com/dana-vex-example
  entities: [Dana Vex, dana@example.com, github.com/dana-vex-example]
  provenance: {source: "import:old-resume.pdf", trust: import_unconfirmed}
- id: role
  kind: experience
  text: Data Engineer at Northwind Analytics
  organization: Northwind Analytics
  title: Data Engineer
  location: Boston, MA
  entities: [Northwind Analytics]
  dates: {start: "2024-06", end: "2025-08"}
  provenance: {source: "import:old-resume.pdf", trust: import_unconfirmed}
- id: queue
  kind: experience_detail
  parent: role
  text: Cut the review queue to 300 items using Python
  numbers: {queue: {value: 300}}
  entities: [Python]
  provenance: {source: "import:old-resume.pdf", trust: import_unconfirmed}
```

- `kind` is one of `experience`, `experience_detail`, `education`, `project`,
  `skill`, `links`, `summary`.
- An `experience`, `education` or `project` fact carries the entry header as
  structured fields: `organization`, `title` and `location`, exactly as they
  should print. A resume entry's header must equal them. A shortened title
  doesn't count, since dropping "Intern" is inflation.
- A detail fact names its role in `parent`. A bullet may cite only its own
  entry's facts, or their children.
- `entities` holds names and tools the fact states. Tool names are matched
  through an alias table, so `k8s` and `Kubernetes` are one skill. List every
  acronym and every name that holds a digit ("GPA", "SEC", "SHA-256", "Form
  4", "AT&T"): a bullet may use one only if a cited fact lists it, and the digits of a
  listed name that the fact's text also states are read as part of the name,
  not as a quantity.
- A name that opens with a digit or holds an ampersand ("7-Eleven", "23andMe", "8-K",
  "AT&T") may also stand in the fact's `organization`. A line must spell it the same way.
- One that could be an amount, "3M" the employer or "10x" the platform, is read as the
  name only as "3M's" or with a company word right after it: "3M Company", "3M Co.", "3M
  Corporation". Anywhere else, "at 3M" included, it is a quantity, and the refusal says
  what to write. A number and separate words ("5 Guys", "12 People") is always
  read as a quantity.
- One fact per skill, never one per printed line of a skills section: you
  confirm or decline a fact whole, so a line of six languages cannot lose the
  one you would not claim.
- One `links` fact holds your name, email, phone and links as `entities`.
  The resume's identity block must match it exactly.
- Record a percentage with `unit: "%"`. A count can never be backed by a
  percentage.
- `dates` use `YYYY-MM`. Leave out `end` for a role that has not ended; that is
  what lets a resume say "Present". For a degree still under way, give `end` and
  `expected: true`: the resume then prints "Expected May 2027", and is refused if
  it leaves the word out.
- The city in your contact line goes in the `links` fact's `location`, and in the
  document's `identity`. A build notes it when the page leaves it out.
- A fact is never edited once confirmed, and none is ever deleted. While it
  is a draft, add it again with `--replace`. Once confirmed, retire it with
  `callback facts retire` and add the correction under a new id.
  `callback facts check` finds a fact that would fail as a bullet while it is
  still a draft.
- A fact is usable only after `callback facts confirm`. That command reads your
  answers from the terminal itself (`/dev/tty`; on Windows, the console), so piping in "y" does not work,
  and the write guard refuses it when an assistant runs it through a wrapper
  that fakes a terminal. It guards against accidental confirmation, and against
  an assistant being talked into it. It is not a lock against a program built to
  get round it, or one that edits the store file directly.

## The resume document

`build` takes a YAML resume whose bullets and entry headers cite fact ids:

```yaml
identity: {name: Dana Vex, email: dana@example.com}
sections:
- title: Experience
  entries:
  - heading: Northwind Analytics
    subheading: Data Engineer
    start: Jun 2024
    end: Aug 2025
    sources: [role]
    bullets:
    - {text: Cut the review queue to 300 items using Python, sources: [queue]}
- title: Skills
  skills: [Python]
```

A short summary can stand above the sections. Each sentence cites facts and is checked exactly as a
bullet is; it may cite any of your confirmed facts, or one of kind `summary`, which is a statement
about you as a whole and belongs to no job:

```yaml
summary:
- {text: Data engineer who works in Python., sources: [role, queue]}
```

It prints as one paragraph under the heading "Summary", in the PDF, the report and the text export.
More than three sentences or 60 words is a layout warning.

Built as written, the example above gives `WARN`: one bullet is under the
two-per-role layout floor. Warnings are advice, and every other gate passes.

When the resume is finished, say "ask me about it" to Claude ("ask me about my resume" in a new
session). It asks what an interviewer might about a line, one question at a time and at most five,
and you answer in your own words. Where an answer doesn't cover the line, Claude offers a plainer
wording from your confirmed facts, or to take the line out if you had no part in it. It writes no
answers for you, and nothing you say becomes a fact unless you confirm it in your terminal. Stop
whenever you like. [One exchange](example/defend.md), with a made-up person, shows how it goes.

## Cover letters

`callback letter <letter.yaml>` renders a letter to
`outputs/<job>/draft/cover-letter.pdf` and checks it against your facts and
the posting saved at `inbox/<job>.md`. The posting's first line must read
`# <role> - <company>`.

```yaml
identity: {name: Dana Vex, email: dana@example.com}
job_id: acme-ml-intern
company: Acme Robotics
role: Machine Learning Intern
greeting: Dear Hiring Team,
brief: ai-ml-engineering   # optional: the field brief the style check uses
paragraphs:
- - {kind: courtesy, text: I am applying for the Machine Learning Intern role at Acme Robotics.}
  - {kind: employer, text: Acme Robotics is building a perception data platform., sources: [posting]}
- - {kind: candidate, text: At Northwind Analytics I brought the review queue down to 300 items with Python., sources: [role, queue]}
  - {kind: courtesy, text: Thank you for your consideration.}
closing: Sincerely,
```

Every sentence declares what it is about:

- **`candidate`**: a claim about you. It cites your facts, never the
  posting, and is checked exactly like a resume bullet. It may not name the
  company.
- **`employer`**: about the job. It cites `posting` and nothing else,
  begins with the company's name or "The role", "The position", "The
  internship" or "The team", and never speaks about you. Any number, tool,
  name or claim word in it must appear in the posting. Its ordinary wording
  is not compared with the posting.
- **`courtesy`**: one of a short fixed list of sentences ("Thank you for your
  consideration.", "I am applying for the {role} role at {company}.").

Also checked:
- Each sentence must be a single sentence.
- The greeting must be a salutation, and the closing one of a fixed set
  ("Sincerely,", "Best regards,", …).
- The company and role must each be a segment of the posting's first line.
- The letter fails if it runs past 300 words, uses commitment or negotiation
  language (salary, compensation, availability, "available to start",
  relocation, visa or sponsorship, start date, notice period, "willing to"),
  or reuses a resume bullet verbatim.
- Every sentence but a courtesy one from the fixed list is held to the style
  rules: a stock phrase fails, and so, when the letter names a brief, do that
  brief's phrases to avoid and six words copied from one of its exemplars (see
  **Style** below).
- The PDF is screened for hidden text.

## What the gates look at, and what they do not

**They check that:**
- Every number, date and recognised tool in a bullet, or in a sentence of the
  summary, appears in the confirmed facts it cites. A number counts in digits
  (`.5M`, `x40`) and in words ("twenty-five", "a twenty-person team", "a third",
  "fivefold"); the few forms left out are listed under
  [limitations](limitations.md#what-the-checks-cannot-know).
- Every capitalised name that doesn't start a sentence (a client, an award, a
  title) also appears there, in any script that has capitals.
- So does every claim word: award, patent, promoted, founded, valedictorian,
  doubled, hundreds, "led a team" and the rest of a fixed list.
- A bullet cites only its own entry's facts.
- Every header field an entry prints (organization, title, location, both
  dates) equals the same cited confirmed fact's field, ignoring case and
  spacing. A field may be left out.
- The identity block equals a confirmed `links` fact, and section titles come
  from a fixed list.
- Every listed skill has confirmed backing.
- A naive text extractor reads the critical fields of the rendered PDF back in
  order.
- The PDF carries no hidden text of the kinds the screen knows ([what it can't see](limitations.md)).

**They do not check:**
- Ordinary verbs and nouns. "Led the migration" and "helped with the
  migration" are not distinguished, so read every bullet before you send it.
- Whether a posting's requirements are covered. That is advice the skill gives,
  never a gate.

**The write guard.** Loaded as a plugin, callback installs a `PreToolUse` hook
(`hooks/write_guard.py`, started by `hooks/run_guard.sh` with the first of `python3`, `python`
or `py` that runs Python 3.10+, or one uv has; with none, every guarded call is refused once you have facts on
file, and before that only one that mentions callback)
that refuses an assistant's attempt to:
- write the fact store;
- write anything under `final/` or `packet/`;
- write the guard itself;
- run `callback facts confirm`, `callback facts retire` or
  `callback notes activate`.

For Bash it resolves the paths a command names, including after a `cd`. It
reads the command's text, so a command that names a protected file is refused
even where the name is only data, such as a quoted string or a here-document
recording where a fact came from. Put that text in a file and pass the file's
path. It guards against accidental writes; it is not a sandbox. A command that builds
its path at run time is not caught.

**Style** fails a stock phrase from a fixed list ("spearheaded",
"results-driven", "passionate about"; words that are technical terms in some
field, such as "leverage", only in the filler phrases listed) and,
when a document names a brief with `brief: <field>`, that brief's own
phrases to avoid and any six consecutive words copied from one of its exemplars.
Words are counted as tokens, so a hyphen, apostrophe or decimal point splits
one, and a run of six words the cited facts also contain is not copying. A
brief whose `callback brief check` fails is refused before any document is
checked against it. Style runs on resume bullets and on every letter,
form-answer and outreach sentence but a courtesy one from the fixed list, and
warns on a resume bullet with no digit and none of its cited facts' entities,
except one about a degree: coursework is not an outcome to put a number on.

**Layout lints** (a bullet over two lines, fewer than 2 or more than 6
bullets for a role, more pages than your profile allows, a near-empty last
page) can only warn. They never fail a document. The page limit is one unless
you raise it with `callback profile --pages 2`; it belongs to you, not to a
draft, so a document cannot grant itself a second page.

## The MCP server

The plugin registers `callback-mcp` (see `.mcp.json`), which serves the same
checks as tools: `import_resume`, `facts_add`, `facts_list`, `facts_check`, `build`, `put_back`
(`callback build --last-passed`), `page_limit`, `read_again`, `copy`, `receipts` ([receipts.md](receipts.md)) and `letter` for a resume or letter,
and the ones [tracker.md](tracker.md) lists for the rest. Each wraps
the function the command line calls, so a result is identical whichever way it is reached, and
a failure is a tool error, never an empty result. `facts confirm`, `facts
retire`, activating a note, and `delete-all` are deliberately not tools: only the candidate, at a
terminal, may make a fact usable, make a note something sessions follow, or
erase the data home.
