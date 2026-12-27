## What the gates check (so you know what "fix the document" means)

A sentence of the summary is held to everything a bullet is; findings call it "summary, sentence 1". Its first word is checked too: a name no cited fact
states is refused, and a word that may be one warns. Ask the user, or reword the opening.

A grounding pass means "no unsupported number or name found; meaning not checked". Never tell the
user their bullets are verified or true because of it. `build` returns `read_yourself`: each bullet it
let through beside its facts. The report shows the user the same list, for them to read. "Lines to read again" is
Claude's own second reading (`read_again`), not a gate: it changes no verdict, and an empty one proves nothing.

| Gate | Fails when |
|---|---|
| grounding | a bullet's number (spelled-out too), date, tool, mid-sentence capitalised name or claim word (award, promoted, doubled, …) is absent from the facts it cites, or it cites an unconfirmed or unknown fact |
| claims | the header isn't one cited fact's `organization`/`title`/`location`/dates exactly, "Expected" included; a bullet cites another entry's fact; a line of the summary holds two sentences; the identity block isn't a confirmed `links` fact; a section title isn't a standard one; a skill group's label isn't a category name from `SKILL_GROUP_LABELS` ("Languages & Tools", "Machine Learning"); a skill has no confirmed backing |
| roundtrip | a naive ATS parser can't read back a critical field in order; warns on a skill it couldn't read |
| hidden | text a human can't see: white or tiny text, off-page text, an unpainted rendering mode, odd Unicode, metadata |
| skills | never fails by itself: a skill no confirmed fact backs fails `claims`, and warns here too. A confirmed skill that nothing on the page shows (no grounded bullet names it, and no confirmed fact belonging to an entry on the page lists it in `entities`) is a note and holds nothing back. A skill named only in a bullet that failed grounding warns |
| lints | warns on layout: a bullet over two lines, fewer than 2 or more than 6 bullets for a role, a summary over 3 sentences or 60 words, more pages than the user's profile allows, a near-empty last page |
| style | fails a stock phrase ("spearheaded", "results-driven", a brief's own `phrases_to_avoid`) or six consecutive words copied from an exemplar of the document's brief, counted as word tokens (a hyphen, apostrophe or decimal point splits a word) and not counting wording the cited facts already contain; warns on a bullet with no digit and none of its cited facts' entities, except on a line about a degree, and on a line that says I, me, my or myself |
