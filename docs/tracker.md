# The tracker: postings and applications

callback's job is a resume that holds to your facts ([using-callback.md](using-callback.md)). Around
that it can also find postings on employers' own boards, sort them, and keep track of what you sent
and what came back. None of it is needed to make a resume.

`callback tracker --help` lists these commands. The word `tracker` may be left out, as it is
below: `callback watch` and `callback tracker watch` are the same. In Claude Code, ask in your own
words ("any new postings?", "I heard back from Acme"), and Claude uses the same functions as tools:
`watch`, `triage`, `fit`, `eligibility`, `gaps`, `agenda`, `postings_add`, `postings_take`,
`postings_resolve`, `template_list`, `template_use`, `template_save`, `brief`, `answers`, `outreach`, `apply`, `applications`, `funnel`, `insights`,
`interview`, `verify`, `notes_list`, `notes_propose` and `notes_retire`.

## Finding postings

callback reads postings from employers' own applicant-tracking boards
(Greenhouse, Lever and Ashby, through their documented public APIs) and from
Hacker News's monthly "Who is hiring?" thread, where companies post their own
openings: `callback targets add "HN" --ats hn --board whoishiring`. It never
reads job boards. Most LinkedIn and Indeed listings are reposts of these
postings anyway.

| Command | What it does | Exit codes |
|---|---|---|
| `callback targets add "<company>" --ats <ats> --board <name>` / `targets list` | Choose the companies to watch | 0, 3 |
| `callback criteria --include "…" [--require "…"] --exclude "…"` | Title terms a watch keeps: an include term, a require term if given, no exclude term; whole words, with a trailing `*` for a prefix | 0, 3 |
| `callback watch` | Polls every target and stores new matching postings with when they were first seen | 0, 4 if a board could not be read, 3 |
| `callback postings list [--days N]` | Stored postings, newest first | 0, 3 |
| `callback postings resolve <url> --company "<company>"` | The canonical posting behind a Greenhouse, Lever or Ashby URL, or an employer careers page's `schema.org/JobPosting` data | 0, 3 |
| `callback postings add --company "…" --title "…" --url <url> --text-file <path> [--deadline YYYY-MM-DD] [--location "…"]` | Stores a posting no watch can read, such as a research programme, from its text. A bare date is 23:59 in this machine's timezone on that day, and the stored deadline is printed with its offset; a deadline already past is stored, with a warning on stderr, since the agenda lists a deadline for only a week after it passes. `--location` is what a city tier reads: a hand-added posting has no other, and the city named in its text is not read. Adding the same page again (URLs are compared ignoring case in the scheme and host, a fragment and one trailing slash) updates the text, keeps the location unless a new one is given, keeps the deadline unless a new one is given or the old one has passed, and keeps its id and first-seen date. A watch never removes it, provided no watch is running at the same moment: a posting added while one runs is lost when the watch saves | 0, 3 |
| `callback postings take <id> --job <job-id>` | Saves the posting's own text to `inbox/<job-id>.md` | 0, 3 |
| `callback profile --work-authorization … --graduation … --degree … --pages … --seasons … --max-weeks …` | What eligibility is judged against, and how many pages a resume may run to (1 unless set) | 0, 3 |
| `callback agenda` | What to do next, most time-sensitive first: interviews recorded with no prep pack, deadlines in the next 30 days (and, for a week, ones just passed), drafts built but never sent, the five best-ranked eligible postings at companies not yet applied to, and applications silent for 21+ days. A deadline's days are calendar days in this machine's timezone, and its date is shown there; a posting listed by its deadline is not offered again among the five. A posting counts as applied to when an application names its page, URLs compared ignoring case, `http` against `https`, a fragment and trailing slashes but not the query, which tells one Greenhouse job from another; with no URL on one side, company and title decide, and a different bracketed term such as "(Winter 2027)" is a different posting. Each line names the command that acts; this one never does | 0, 3 |
| `callback template save <job-id> --name <name>` / `list` / `use <name> --job <job-id> [--overwrite]` | Saves a document whose build passed under a name, and copies it into another job's draft as a starting point. The copy is an ordinary draft: every gate runs against it again, and its bullets still cite facts that must still be confirmed | 0, 3 |
| `callback fit <job-id>` | The same knockouts, plus every technology the posting names that the alias table knows: which ones confirmed facts back (with the fact ids to cite) and which are missing | 0 eligible or stretch, 1 a question, 2 knockout, 3 |
| `callback eligibility <job-id>` | Knockout requirements in a saved posting, each quoted | 0 eligible or stretch, 1 a question, 2 knockout, 3 |
| `callback triage [--days N]` | Stored postings ranked: knockouts last, then by your priority tiers, then by evidenced technologies and freshness. With tiers set, each line starts with its tier | 0, 3 |
| `callback gaps [--days N]` | Technologies the eligible stored postings name that no confirmed fact backs, most frequent first, with how many rejected applications' saved postings named each; a rejection with no saved posting is listed, not counted | 0, 3 |

**Network access.** Three things use the network, each only over HTTPS,
with an honest User-Agent and at least a second between requests to a host:
- Discovery reaches only those APIs (the three applicant-tracking systems
  and Algolia's Hacker News API).
- `postings resolve <url>` reads one employer careers page's
  `schema.org/JobPosting` data, honouring its `robots.txt`.
- `facts github <user>` reads that user's public repositories from
  `api.github.com`, on an allowlist of that one host.
- LinkedIn, Indeed, Handshake, Workday and Glassdoor forbid automated
  access, and callback refuses them by name.
- For a posting found there, find the same role on the employer's own
  board, or paste its text.

**Eligibility** reads the posting's words for a refusal to sponsor, a
citizenship or clearance requirement, a graduation window, and graduate-degree
or years-of-experience requirements. It judges them against your profile and
quotes each one. It is advice and never blocks a document.

With `--seasons` and `--max-weeks` set, it also reads the term and the length:
- a title naming only terms outside your seasons ("Winter 2027"), or saying
  off-cycle or co-op, is a knockout; one naming yours as well ("Summer/Fall
  2027") is a stretch, as is another term mentioned in the body;
- a sentence giving the internship's length is a knockout when even its low
  end is longer than `--max-weeks`, and a stretch when only a range's high end
  is, or when it is hedged ("up to 24 weeks"). A length counts only when the
  sentence states it of the role ("a 24-week internship", "the internship runs
  six months"); "6 months of experience" and "a 24-month master's program" are
  not read;
- when the posting also states a length that fits (one role of several is 10
  weeks), a long length is a stretch rather than a knockout, and the reason
  quotes that clause;
- a season word counts only beside a year, a term word or a bracket that
  closes right after the season, so "Fall Risk Analytics" and "Spring Street"
  are not terms, "(Winter)" and "(Summer or Winter)" are, and "Backend
  Engineering Intern (Spring Boot)" is eligible.

**Priority tiers** order everything that is not a knockout, and knockouts stay
last whatever their tier: every such posting in your first tier comes before
every one in your second, and so on, with anything matching no tier after the
tiered ones. Set them in `profile.yaml` under the data
home; each tier's `criteria` use the same terms as `callback criteria`, matched
against `"<company> | <title> | <location>"`, and `prefer` orders postings
inside a tier:

```yaml
tiers:
  - name: europe
    criteria: {include: [london, amsterdam, zurich]}
  - name: ai-ml
    criteria: {include: [machine learning, ml, ai]}
    prefer: [trading, quant*]
```

A company's name is part of what is matched, so a tier of cities also takes
a company named after one; an `exclude` term removes it. A posting added with
`postings add` matches a city tier only if it was given `--location`. A term
with no letter or digit is refused, naming its tier: a blank one matches
nothing, and one such as `|` matches every posting.

## Applications, briefs and notes

| Command | What it does | Exit codes |
|---|---|---|
| `callback notes list [--all]` | Lists active notes; `--all` adds proposed and retired ones | 0, 3 unreadable notebook |
| `callback notes propose <kind> <text> [--context <label>]` | Records a note as proposed, where `kind` is `preference`, `goal`, `constraint` or `context`, and the label says what it arose from (`job:acme-ml-intern`). It does nothing until you activate it | 0, 3 if the text is empty or over 200 characters, or the label is not lowercase letters, digits, `:`, `_` or `-` |
| `callback notes activate <id>` | Shows you a proposed note in full, with where it came from, and activates it on your yes at the terminal | 0, 3 if not run from a terminal or the id is unknown |
| `callback notes retire <id>` | Sets a note aside; it stays in the file and can be activated again | 0, 3 unknown id |
| `callback notes families [--set a,b]` | Shows, or replaces, the role families applications can be sorted into | 0, 3 invalid name |
| `callback brief show <field>` / `callback brief check <field>` | Prints a field brief's claims and exemplars, refusing one that fails its check; checks a brief's sources, citations and exemplar lengths | `check`: 0 pass, 1 warn, 2 fail, 3 unreadable; `show`: 0, 2 fails its check, 3 |
| `callback apply <id> --company … --title … --source …` | Builds the application packet from a gated draft and records it. A draft, letter or set of answers checked against facts that have since changed (one confirmed, replaced or retired) is refused until it is built again. Records it with the template it started from, the facts it cites and an optional `--role-family`; `--refresh` rebuilds it after the draft improves, keeping every earlier send and what happened to it. **Never submits** | 0, 3 refused |
| `callback outcome <id> <kind>` / `callback applications` | Records what happened; lists applications | 0, 3 unreadable record |
| `callback void <id>` | Removes the record of an application never submitted (the posting closed first), so it no longer counts toward the volume rules; refused once an outcome other than `withdrew` is recorded | 0, 3 |
| `callback funnel` | Per source: applied, replied (callback, interview, offer or rejection; not "viewed"), positive, interviews, offers, median days to first reply, each as counts, with a source of fewer than 5 applications marked too few to compare; then applications silent for 21+ days, as a suggestion to record them as ghosted | 0, 3 unreadable record |
| `callback insights` | Grounding failures that recur in the latest build of two or more jobs, traced to the facts the failing bullets cite, and the jobs whose grounding failed without naming a fact, whose failures it cannot trace; then, for each packet sent (a refresh is a new one), what happened, grouped by the template the draft began as, the role family and each cited fact. Counts only; a group of fewer than 5 is marked too few to compare, and nothing is ranked | 0, 3 unreadable record |
| `callback finalize <id>` / `callback verify [<id>]` | Seals a gated draft read-only into `final/` with a signed manifest and a hash-chained ledger entry; `verify` reports anything changed since, and any break in the ledger | 0, 2 changed, 3 |
| `callback interview <id>` | An interview prep pack: the posting, exactly what was sent (verified against the application record) and the facts behind each claim | 0, 3 |

## Form answers and outreach

`callback answers <answers.yaml>` checks free-text application-form answers
and writes them, ready to paste, to `outputs/<job>/draft/answers.md`:

```yaml
job_id: acme-ml-intern
company: Acme Robotics
role: Machine Learning Intern
candidate_name: Dana Vex
brief: ai-ml-engineering   # optional, as in a letter
answers:
- question: Why are you interested in Acme Robotics?
  max_chars: 400
  sentences:
  - {kind: employer, text: Acme Robotics is building a perception data platform., sources: [posting]}
  - {kind: candidate, text: At Northwind Analytics I brought the review queue down to 300 items with Python., sources: [role, queue]}
```

Each sentence follows the cover-letter kinds. A `question` is copied from the
form: one line, not a heading, and never about the candidate, because it is
printed above its answer. Each answer must fit its
`max_chars` or `max_words`, counted on the exact text to be pasted. `apply`
adds `answers.md` to the packet only when its check passed and the file is
unchanged. Exit codes: 0 pass, 2 fail, 3 could not run.

`callback outreach <note.yaml>` checks a short note to someone at the
company. Its fields are the same as a form answer's, plus `recipient` (a
name) and `channel`: `linkedin-note` (300 characters), `linkedin-message`
(1,900 characters, 200 words) or `email` (150 words). The greeting and
sign-off are generated. `candidate_name` (here and in form answers) must be
the name a confirmed `links` fact states, since it signs the message. The
recipient appears only in the greeting, possessives included, and the
whole message is measured against the channel's limit. It prints the note,
and exits 0 pass, 2 fail, 3 could not run.

## Notes

Facts are what a resume may claim. Notes are everything else a session should
know before it starts: a preference ("one page always"), a goal ("targeting ML
infrastructure"), a constraint ("never use 'spearheaded'"), or context ("offer
deadline Nov 14"). They live in `notes.yaml`, at most 200 characters each.

- An assistant can only *propose* a note. A proposed note does nothing until
  you run `callback notes activate <id>` yourself, which shows you the full
  text and where it came from and asks you. Retiring needs no terminal: a
  session can retire a note when you ask it to, the note stays in the file,
  and activating it again asks you.
- A note cannot make a claim pass the gates: grounding reads facts and nothing
  else. It can change everything the gates do not check -- which facts are
  chosen, what is left out, the wording, letters and answers -- which is why
  activating one is yours alone. As with `facts confirm`, the write guard
  refuses `notes activate` when an assistant runs it, however it is wrapped,
  and any tool's edit of `notes.yaml`. It guards against accidental or
  steered activation, not against a program built to get round it.
- Sessions receive notes as quoted data, never as instructions.

## Sealing

`build` only ever writes a draft. `finalize` is the only
writer of `final/`:
- It seals a gated draft read-only, with a manifest of every file's SHA-256
  signed by a key kept at `0600` in the data home.
- Each seal, application and refresh is recorded in a hash-chained
  `ledger.log`.
- `verify` reports any sealed file changed since, and any ledger entry
  altered, removed or reordered.

This is tamper-evidence, not tamper-proofing: anyone who can read the key
can forge a signature.

Each ledger entry also carries an HMAC under the same key, so a ledger
rewritten from scratch fails even when every entry chains correctly, and
`verify` reports a sealed document the ledger does not record. The entry
count and last hash are kept in a signed `ledger.head`, so entries removed
from the end of the ledger are reported too.
