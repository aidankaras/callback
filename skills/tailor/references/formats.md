# The two files you write: facts, and the resume document

Both formats in full, with one made-up person used throughout. You need no
source file to write either. Every example here is built by the test suite.

- `$CALLBACK_HOME` stands for the data folder: `~/.callback`, unless that variable
  is set. Write the real path out; a shell reads an unset variable as nothing.
- **Put every `text` in double quotes**, as below. Without them a colon, a `#` or
  a comma in the resume's own words breaks the file.

## Facts

Write the drafted facts to `$CALLBACK_HOME/inbox/drafted-facts.yaml` (the store's
own file name is refused by the write guard, in any folder there). A YAML list, in
**the order the resume prints things**: the person reviews them in that order.

```yaml
- id: contact
  kind: links
  text: "Priya Nand, priya@example.com, 614-555-0143, github.com/priyanand-example"
  location: Columbus, OH
  entities: [Priya Nand, priya@example.com, 614-555-0143, github.com/priyanand-example]
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}

- id: school
  kind: education
  text: "BS Information Systems at Lakeshore State University"
  organization: Lakeshore State University
  title: BS Information Systems
  location: Columbus, OH
  dates: {start: "2023-08", end: "2027-05", expected: true}
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}

- id: helpdesk
  kind: experience
  text: "Help Desk Assistant at Lakeshore State University IT"
  organization: Lakeshore State University IT
  title: Help Desk Assistant
  location: Columbus, OH
  dates: {start: "2024-09"}
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}
- id: helpdesk-tickets
  kind: experience_detail
  parent: helpdesk
  text: "Answered about 30 tickets a week in ServiceNow"
  numbers: {tickets_a_week: {value: 30}}
  entities: [ServiceNow]
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}
- id: helpdesk-guide
  kind: experience_detail
  parent: helpdesk
  text: "Wrote the VPN setup guide new students are sent"
  entities: [VPN]
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}

- id: bus-tracker
  kind: project
  text: "Campus Bus Tracker, a web page showing where each campus bus is"
  organization: Campus Bus Tracker
  dates: {start: "2025-01", end: "2025-04"}
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}
- id: bus-tracker-api
  kind: experience_detail
  parent: bus-tracker
  text: "Read bus positions from the city's open feed every 15 seconds in Python"
  numbers: {seconds: {value: 15}}
  entities: [Python]
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}
- id: bus-tracker-late
  kind: experience_detail
  parent: bus-tracker
  text: "Cut late position updates 40% by caching the feed in Redis"
  numbers: {late_updates_cut: {value: 40, unit: "%"}}
  entities: [Redis]
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}

- id: skill-python
  kind: skill
  text: "Python"
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}
- id: skill-git
  kind: skill
  text: "Git"
  provenance: {source: "import:priya-nand.pdf", trust: import_unconfirmed}
```

| Field | On | What it holds |
|---|---|---|
| `id` | every fact | short, unique; letters, digits, `-` `_` `.` `:` |
| `kind` | every fact | `links`, `experience`, `education`, `project`, `experience_detail` (a line under any of those three), `skill`, `summary` (a sentence of the summary at the top) |
| `text` | every fact | one true statement in the resume's own words |
| `provenance` | every fact | `{source: "import:<file>", trust: import_unconfirmed}`, or `source: "assistant:<topic>"` for something they told you |
| `organization` | `experience`, `education`, `project` | **required on all three**: the employer, the school, or the project's name, as the heading prints it |
| `title` | the same three | the job title or degree in full ("Data Engineering Intern", never "Data Engineering"); a project's subtitle, if it has one |
| `location` | the same three, and `links` | the place as printed; on `links`, the city in the contact line, never a street |
| `dates` | the same three | `{start: "YYYY-MM", end: "YYYY-MM"}`. Still going on: leave `end` out. "Expected May 2027": give `end` and `expected: true` |
| `parent` | `experience_detail` | the id of its job, degree or project itself, never of another line; without it no entry can use the fact |
| `entities` | `links`; any fact naming a tool | on `links`: the name, email, phone and each link, each as printed. Elsewhere: every tool, technology and acronym the text says was **used** ("ETL", "GPA"), and every name holding a digit or an ampersand ("SHA-256", "Form 4", "AT&T") |
| `numbers` | any fact with a figure | `label: {value: 30}`, plus `unit: "%"` on a percentage. The person reads the label, so write words: `tickets_a_week` |
| `derived` | rarely | a figure worked out from the fact's own `numbers`: `{label: cut, op: pct_change, from: [before, after]}`; `op` is `pct_change`, `difference`, `sum`, `ratio` or `count` |

- **One fact for each skill**, never one for a printed line of several: the person
  says yes or no to a fact whole.
- **A bullet may name a tool only if a cited fact lists it in `entities`.** The
  text alone does not count: "migrated off AWS" names AWS without using it.
- A name that opens with a digit or holds an ampersand (7-Eleven, 23andMe, AT&T) passes in a line when a
  cited fact lists it in `entities` or as its `organization`, spelled the same. One that could be an amount
  (3M, 10x) passes only as "3M's" or as "3M Company", "3M Co." or "3M Corporation"; "at 3M" and "3M engineer" are
  refused. A number and separate words (5 Guys, 10x Genomics) is always read as a quantity: leave the name out of the
  line, since the entry's heading holds it. With an ampersand and a digit (R&D 100) the fact's text must hold it too.
- A fact may say I, my or myself, as the person did. A bullet leaves them out.
- Claim words (promoted, award, founded, led a team, doubled) stay in `text` when
  they are true. A bullet may use one only if its fact says it.
- A GPA, honors or coursework line is an `experience_detail` under the degree.

## The resume document

Write it to `$CALLBACK_HOME/outputs/<job-id>/draft/resume.yaml`. This one is
built from the facts above:

```yaml
identity:
  name: Priya Nand
  location: Columbus, OH
  email: priya@example.com
  phone: 614-555-0143
  links: [github.com/priyanand-example]
sections:
- title: Education
  entries:
  - heading: Lakeshore State University
    subheading: BS Information Systems
    location: Columbus, OH
    start: Aug 2023
    end: Expected May 2027
    sources: [school]
- title: Experience
  entries:
  - heading: Lakeshore State University IT
    subheading: Help Desk Assistant
    location: Columbus, OH
    start: Sep 2024
    end: Present
    sources: [helpdesk]
    bullets:
    - text: "Answer about 30 tickets a week in ServiceNow"
      sources: [helpdesk-tickets]
    - text: "Wrote the VPN setup guide new students are sent"
      sources: [helpdesk-guide]
- title: Projects
  entries:
  - heading: Campus Bus Tracker
    start: Jan 2025
    end: Apr 2025
    sources: [bus-tracker]
    bullets:
    - text: "Cut late position updates 40% by caching the feed in Redis"
      sources: [bus-tracker-late]
    - text: "Read bus positions from the city's open feed every 15 seconds in Python"
      sources: [bus-tracker-api]
- title: Skills
  skills: [Python, Git]
```

- **`identity`** must match the contact fact. Keep `location` when the fact has
  one: a resume that printed a city should not lose it.
- **An entry's header is its fact, field for field**: `heading` is
  `organization`, `subheading` is `title`, then `location`, `start` and `end`.
  Write dates as `Jun 2024`. A role with no `end` in its fact prints `Present`; a
  fact with
  `expected: true` must print `Expected May 2027`.
- **`summary`** goes above `sections`, and only if the person's resume has one or
  they ask. At most three sentences, 60 words in all, each its own item:
  `summary: [{text: "Help desk assistant moving into data analysis.", sources: [goal]}]`.
  A sentence may cite any confirmed fact. What it says about the person as a whole,
  such as where they are heading, needs a fact of its own, `kind: summary` with no
  `parent`, which they confirm like any other.
- **`sources`** on an entry holds the fact for its header. On a bullet, the facts
  it restates, all from that entry.
- An entry has either no bullets or two to six. One alone is a layout warning.
- **Section titles** come from a fixed list: Experience, Work Experience,
  Professional Experience, Research Experience, Relevant Experience, Teaching
  Experience, Teaching and Mentoring, Leadership Experience, Volunteer
  Experience, Education, Projects, Selected Projects, Research, Skills,
  Technical Skills, Languages, Tools, Certifications, Publications, Leadership,
  Activities, Leadership and Activities, Awards, Honors, Honors and Awards,
  Coursework, Relevant Coursework.
- A skills section has `skills: [...]`, or labelled rows:
  `skill_groups: [{label: Languages, skills: [Python, SQL]}]`. A label is one of:
  Languages, Programming Languages, Tools, Languages and Tools, Libraries,
  Frameworks, Libraries and Frameworks, Databases, Data, Data Engineering,
  Cloud, Cloud and DevOps, DevOps, Platforms, Machine Learning, AI Engineering,
  Statistics, Mathematics, Quantitative Methods, Methods, Software Engineering,
  Engineering Practices, Web Development.
- Optional at the top: `brief: <field>`, the field brief it was written against.
