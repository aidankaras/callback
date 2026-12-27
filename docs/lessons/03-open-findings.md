# 03 — Open findings, and the defect class to watch

Defects found and verified but not yet fixed. Each entry is a reproduction, not a
description: paste it and watch it fail. Delete an entry when its fix lands and a
test pins it.

## Open

### A hedge anywhere earlier in the sentence softens a length knockout

`_role_lengths` treats a length as hedged when a hedge appears anywhere between
the clause start and the number, so "up to" qualifying a head count turns a
24-week role into a stretch. Admit direction: the posting is shown, not hidden.
Narrower reading: a hedge immediately before the number.

```python
from core.triage import Profile, check_eligibility

p = Profile(
    work_authorization="permanent resident",
    graduation="December 2026",
    degree="master",
    seasons=("summer",),
    max_weeks=12,
)
for t in [
    "We take 10 students for a 24-week internship.",
    "We take up to 10 students for a 24-week internship.",
]:
    print([(f.rule, f.level) for f in check_eligibility(t, p).findings])
# [('duration', 'knockout')]
# [('duration', 'stretch')]
```

### A "Graduates:" label hides a season

With the same profile, "Fall 2027 internship." is a season stretch;
"Graduates: Fall 2027 internship." produces no season finding at all. Admit
direction again.

### A skill that wraps at its own hyphen fails the round trip

`_find_skill` rejoins a skill split between words, not one split after a hyphen it
contains. When "scikit-learn" breaks across two lines a true resume gets a warning, and a
very short one, like this, is refused because too large a share of its letters is missing.

```python
import tempfile
from pathlib import Path

from core.checks.roundtrip import check_roundtrip
from core.render.typst import render
from core.resume.models import ResumeDoc

skills = ["Python", "PostgreSQL", "Airflow", "Tableau", "Kubernetes", "TypeScript"]
skills += ["JavaScript", "Snowflake", "Go", "SQL", "R", "Docker", "Linux", "scikit-learn", "Redis"]
doc = ResumeDoc.model_validate(
    {
        "identity": {"name": "Dana Vex", "email": "d@example.com"},
        "sections": [{"title": "Skills", "skills": skills}],
    }
)
out = Path(tempfile.mkdtemp()) / "resume.pdf"
render(doc, out)
print(check_roundtrip(doc, out).verdict)
# fail
```

### An option on a wrapper hides a command from the write guard's rule on parent folders

`_command_name` skips a wrapper's name but not its options, so it takes `-n` for the
command, and a move of the folder above the data home is let through.

```python
import json
import subprocess
import sys

for command in ["nice mv ~ /tmp/x", "nice -n 5 mv ~ /tmp/x"]:
    call = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/"}
    ran = subprocess.run(
        [sys.executable, "hooks/write_guard.py"], input=json.dumps(call), text=True
    )
    print(ran.returncode)
# 2 (refused)
# 0 (let through)
```

## Watch — the round-trip gate's regional matching is the recurring defect class

Most defects found in `core/checks/roundtrip.py` have one shape:
a declared value matched against the wrong region of the extracted text (a
value inside a longer value, one entry's field satisfied by another's, a
section's skills found in the section before or after it). Those found are fixed
and pinned. The approach, containment matching region by region, is prone to this
by construction. Any new declared field or region needs a fixture in which
its value also appears in a neighbouring region, from the start.
