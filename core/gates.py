"""Run every deterministic gate on one rendered document and fold the results.

Each gate predates this module and returns its own shape -- a
`(Verdict, findings)` tuple, a result dataclass, a `(str, findings)` pair.
`run_gates` adapts each into one `GateOutcome`: a verdict and its findings
as text.

Three properties matter more than any single gate:

- **Every gate always runs.** A failure in grounding does not skip the
  hidden-channel screen; the report shows everything wrong with a document
  at once, rather than one defect per rebuild.
- **A gate that raises is a failed outcome, not a crash.** The exception's
  type and message become its finding, and every other gate's outcome is
  still reported. A gate that could not run must never read as one that
  ran and found nothing.
- **A report always carries every gate, once, in `GATES` order, and its
  verdict is derived from them rather than stored beside them.** A report
  missing a gate, or claiming a verdict its outcomes do not support, cannot
  be constructed.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NamedTuple

from core.briefs import Brief
from core.checks.claims import (
    backed_skills,
    check_claims,
    omitted_current_roles,
    omitted_location,
    skills_shown_by_entries,
)
from core.checks.grounding import Finding, FindingKind, Verdict, check_bullet
from core.checks.hidden import check_hidden
from core.checks.lints import Lint, check_lints
from core.checks.openers import opening
from core.checks.roundtrip import check_roundtrip
from core.checks.skills import check_skills
from core.checks.style import resume_findings
from core.profile.models import Fact
from core.resume.models import ResumeDoc

Outcome = Literal["pass", "warn", "fail"]
GateName = Literal["grounding", "claims", "roundtrip", "hidden", "skills", "lints", "style"]

GATES: tuple[GateName, ...] = (
    "grounding",
    "claims",
    "roundtrip",
    "hidden",
    "skills",
    "lints",
    "style",
)

_KNOWN: dict[str, Outcome] = {"pass": "pass", "warn": "warn", "fail": "fail"}

# What a grounding pass means, in the words every surface prints instead of "pass".
# The check reads numbers, dates and names; "led" for "helped with" goes through it
# (the README measures how much does).
GROUNDING_PASSED = "no unsupported number or name found; meaning not checked"
# The first word a reader sees. A false bullet can stand in a document whose gates all
# passed, so that document is never headed "PASS".
_HEADLINES: dict[Outcome, str] = {"pass": "NOTHING FLAGGED", "warn": "WARN", "fail": "FAIL"}


def headline(verdict: Outcome) -> str:
    """A document's verdict as printed above everything else."""
    return _HEADLINES[verdict]


def means(verdict: Outcome) -> str:
    """What a text's verdict covers, for the tools that return one beside it."""
    return "refused: see findings" if verdict == "fail" else GROUNDING_PASSED


@dataclass(frozen=True)
class FactFinding:
    """Why a bullet failed grounding, with the facts it cited.

    The text findings say which bullet failed; this says which facts, so the
    same fault recurring across jobs can be traced to one fact and fixed there.
    """

    kind: str
    facts: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class Unread:
    """A bullet grounding let through, beside the facts it cites. Whether it says
    what they say is for the candidate to read: no gate compares the two."""

    label: str
    bullet: str
    facts: tuple[str, ...]


@dataclass(frozen=True)
class GateOutcome:
    """One gate's verdict and its findings as text; grounding adds them per fact,
    and lists the bullets whose meaning is left to the candidate.

    `notes` are worth reading and never move the verdict: something true and
    allowed that the candidate may still want to know. Anything that should
    hold a document back is a finding."""

    gate: GateName
    verdict: Outcome
    findings: tuple[str, ...]
    fact_findings: tuple[FactFinding, ...] = ()
    unread: tuple[Unread, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def shown(self) -> str:
        """The verdict as a reader should see it: a grounding pass says what it
        covers, since "pass" alone reads as "this bullet is true"."""
        if self.gate == "grounding" and self.verdict == "pass":
            return GROUNDING_PASSED
        return self.verdict


def aggregate(outcomes: Sequence[GateOutcome]) -> Outcome:
    """The document's verdict, from every gate's outcome.

    This is the policy line that decides what "this resume passes" means:
    only a document every gate passed is a pass; one whose gates all passed
    or warned is a warning -- deliverable, but only once someone has read
    why. Anything else fails, including no outcomes at all (nothing was
    checked) and any verdict this function does not recognise: it is
    written as an allowlist, so a verdict string it has never seen can only
    ever fail a document, never pass one.
    """
    verdicts = {o.verdict for o in outcomes}
    if verdicts == {"pass"}:
        return "pass"
    if verdicts and verdicts <= {"pass", "warn"}:
        return "warn"
    return "fail"


@dataclass(frozen=True)
class GateReport:
    """Every gate's outcome, exactly once and in `GATES` order."""

    outcomes: tuple[GateOutcome, ...]

    def __post_init__(self) -> None:
        names = tuple(o.gate for o in self.outcomes)
        if names != GATES:
            raise ValueError(f"a report needs every gate once, in order {GATES}; got {names}")

    @property
    def verdict(self) -> Outcome:
        return aggregate(self.outcomes)


def _grounding(doc: ResumeDoc, facts: Mapping[str, Fact]) -> tuple[GateOutcome, list[str]]:
    """Ground each bullet, and each sentence of the summary, on its own,
    returning the outcome and the texts of those that passed -- the only lines
    that count as evidence for a listed skill."""
    findings: list[str] = []
    by_fact: list[FactFinding] = []
    grounded: list[str] = []
    unread: list[Unread] = []
    failed = False
    for i, (label, bullet) in enumerate(doc.statements()):
        cited = tuple(sorted(set(bullet.sources)))
        unknown = [s for s in bullet.sources if s not in facts]
        if unknown:
            findings.append(f"{label}: cites unknown fact(s) {unknown}")
            # Named per fact too, so a missing fact cited in job after job is
            # reported as recurring rather than lost beside a traced failure.
            by_fact.append(FactFinding("unknown_fact", cited, f"cites unknown fact(s) {unknown}"))
            failed = True
            continue
        verdict, bullet_findings = check_bullet(
            bullet.text, [facts[s] for s in bullet.sources], index=i
        )
        if i < len(doc.summary):
            # A summary sentence may not open with a name its facts do not state;
            # a bullet opens with a verb, and keeps the exemption.
            found = opening(bullet.text, [facts[s] for s in bullet.sources], facts.values())
            if found.names:
                verdict = Verdict.FAIL
                bullet_findings = bullet_findings + [
                    Finding(i, FindingKind.UNSUPPORTED_NAME, f"{name!r} appears in no cited fact")
                    for name in found.names
                ]
        findings.extend(f"{label}: {f.kind}: {f.detail}" for f in bullet_findings)
        if verdict is Verdict.FAIL:
            failed = True
            by_fact.extend(FactFinding(str(f.kind), cited, f.detail) for f in bullet_findings)
        else:
            grounded.append(bullet.text)
            cited_texts = tuple(facts[s].text for s in bullet.sources)
            unread.append(Unread(label, bullet.text, cited_texts))
    if not doc.bullets():
        findings.append("document has no bullets to ground")
        failed = True
    outcome = GateOutcome(
        "grounding", "fail" if failed else "pass", tuple(findings), tuple(by_fact), tuple(unread)
    )
    return outcome, grounded


def _crashed(gate: GateName, error: Exception) -> GateOutcome:
    return GateOutcome(gate, "fail", (f"gate raised {type(error).__name__}: {error}",))


class _Judged(NamedTuple):
    """What one gate decided, before it is named."""

    verdict: Outcome
    findings: tuple[str, ...]
    notes: tuple[str, ...] = ()


def _guarded(gate: GateName, run: Callable[[], _Judged]) -> GateOutcome:
    """Run one gate, naming its outcome here so the name is written once."""
    try:
        judged = run()
    except Exception as error:
        return _crashed(gate, error)
    return GateOutcome(gate, judged.verdict, judged.findings, notes=judged.notes)


def run_gates(
    doc: ResumeDoc,
    facts: Mapping[str, Fact],
    pdf_path: Path,
    *,
    max_pages: int = 1,
    brief: Brief | None = None,
) -> GateReport:
    """Run every gate in `GATES` on `doc` and the PDF rendered from it."""
    try:
        grounding, grounded = _grounding(doc, facts)
    except Exception as error:
        grounding, grounded = _crashed("grounding", error), []

    def claims() -> _Judged:
        result = check_claims(doc, facts)
        city = omitted_location(doc, facts)
        notes = (f"your contact fact gives {city!r} and the contact line leaves it out",)
        return _Judged(result.verdict, result.findings, notes if city else ())

    def roundtrip() -> _Judged:
        result = check_roundtrip(doc, pdf_path)
        # An unrecognised verdict string is treated as a failure, never a pass.
        return _Judged(_KNOWN.get(result.verdict, "fail"), tuple(result.findings))

    def hidden() -> _Judged:
        verdict, found = check_hidden(pdf_path)
        texts = tuple(f"{f.kind}: {f.detail}" for f in found)
        return _Judged("pass" if verdict == "pass" and not found else "fail", texts)

    def skills() -> _Judged:
        result = check_skills(doc, grounded)
        by_entry = skills_shown_by_entries(result.listed_only, doc, facts)
        unshown = [s for s in result.listed_only if s not in by_entry]
        # `check_skills` opens each of its findings with the skill it is about.
        # One about a skill an entry shows is dropped: what it reports is a
        # bullet that failed grounding, which the grounding gate has reported.
        about = {s: [f for f in result.findings if f.startswith(repr(s))] for s in unshown}
        # A skill the candidate confirmed is true whether or not a bullet has
        # room for it, so listing it is noted and holds nothing back. One that
        # nothing confirmed backs still warns here and fails the claims gate,
        # and so does one whose only bullet was refused.
        confirmed = backed_skills(unshown, doc, facts)
        only_listed = [s for s in unshown if s in confirmed and not about[s]]
        warned = [s for s in unshown if s not in only_listed]
        texts = tuple(f for s in warned for f in about[s]) + tuple(
            f"skill {s!r} is listed but no grounded bullet names it and no confirmed fact "
            "under an entry on the page lists it"
            for s in warned
        )
        notes = (
            "listed and confirmed, but no line on the page shows it in use: "
            f"{', '.join(only_listed)}",
        )
        return _Judged("warn" if texts else "pass", texts, notes if only_listed else ())

    def lints() -> _Judged:
        # Layout is advice: a lint can warn, never fail a document. So is
        # selection: leaving a current role off the page is the candidate's
        # call, but never a silent one.
        omitted = [
            Lint("current_role_omitted", f"{org} is a current role and no entry cites it")
            for org in omitted_current_roles(doc, facts)
        ]
        found = sorted(
            [*check_lints(doc, pdf_path, max_pages=max_pages), *omitted],
            key=lambda lint: lint.priority,
        )
        return _Judged("warn" if found else "pass", tuple(f"{x.rule}: {x.detail}" for x in found))

    def style() -> _Judged:
        # A document that names a brief that was not loaded fails this gate:
        # the ValueError becomes a fail through `_guarded`, since skipping the
        # exemplar check would read as having passed it.
        if doc.brief is not None and (brief is None or brief.field != doc.brief):
            raise ValueError(f"the document names brief {doc.brief!r}, which was not loaded")
        fails, warns = resume_findings(doc, facts, brief)
        return _Judged("fail" if fails else "warn" if warns else "pass", (*fails, *warns))

    return GateReport(
        outcomes=(
            grounding,
            _guarded("claims", claims),
            _guarded("roundtrip", roundtrip),
            _guarded("hidden", hidden),
            _guarded("skills", skills),
            _guarded("lints", lints),
            _guarded("style", style),
        )
    )
