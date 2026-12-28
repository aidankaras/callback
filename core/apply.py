"""Hand an application to the candidate, and keep the record of it.

callback never submits an application. Every major platform either requires
the employer's own credentials to post one or forbids automation outright, so
the supported path is a *packet*: the gated resume, the gated cover letter,
the resume as plain text for forms that want it pasted, and a field map for
the form's contact questions. The candidate submits it themselves.

`apply` refuses to build a packet from a draft that did not pass its gates, or
whose PDF, document or facts have changed since it was gated. It also enforces
three volume rules: no second application for the same job, none to the same
employer, title and location within 90 days, and at most 10 in any 24 hours.
Each application is recorded with the SHA-256 of what the packet held, and
outcomes (an interview, a rejection) are recorded against it. Every change to the
record is made under one lock (`core.finalize.record_lock`), from reading it to saving it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, cast

import yaml
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from core.draft import ORIGIN
from core.errors import RecordMended, load_yaml
from core.export.text import to_text
from core.finalize import (
    FinalizeError,
    moment,
    not_before,
    record_event,
    record_lock,
    signed_events,
)
from core.paths import (
    discard_dir,
    job_lock,
    patient,
    private_dir,
    resolve_inside,
    staging_dir,
    write_private,
    write_private_bytes,
)
from core.profile.store import facts_sha256
from core.resume.io import DocumentError, parse_doc
from core.resume.models import ResumeDoc

APPLICATIONS_FILE = "applications.yaml"
MAX_PER_DAY = 10
REAPPLY_WINDOW = timedelta(days=90)

Source = Literal[
    "greenhouse",
    "lever",
    "ashby",
    "workday",
    "linkedin",
    "handshake",
    "indeed",
    "company-site",
    "email",
    "referral",
    "other",
]
OutcomeKind = Literal["viewed", "callback", "interview", "offer", "rejected", "ghosted", "withdrew"]


class ApplyError(RuntimeError):
    """An application, a void or an outcome that was refused or could not be recorded."""


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("timestamps must carry a timezone")
    return value


_LEGAL_SUFFIXES = {"inc", "llc", "ltd", "corp", "corporation", "co", "plc", "gmbh"}


def _norm_name(value: str) -> str:
    without_parens = re.sub(r"\([^)]*\)", " ", value.casefold())
    words = re.sub(r"[^\w]+", " ", without_parens).split()
    while words and words[-1] in _LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def _url_key(url: str) -> str:
    """`url` in a form that is equal for two spellings of one page: case-folded,
    without trailing slashes or an http(s) scheme. The query is kept, since a
    Greenhouse job is told apart only by its `?gh_jid=`. The fragment is
    dropped unless it is a route (`#/job/123`), which a single-page board uses
    to tell one posting from another.

    Looser than the form a hand-added posting is stored under, so that a variant
    spelling of a page already applied to doesn't read as another posting."""
    page, _, fragment = url.strip().partition("#")
    page = page.casefold().rstrip("/").removeprefix("https://").removeprefix("http://")
    if fragment.startswith("/"):
        page += "#" + fragment.casefold().rstrip("/")
    return page


def same_url(a: str, b: str) -> bool:
    """Whether two URLs name one page: see `_url_key`."""
    return _url_key(a) == _url_key(b)


class Target(BaseModel):
    """The posting being applied to, as the candidate describes it."""

    model_config = {"extra": "forbid"}

    job_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    company: str = Field(min_length=1)
    title: str = Field(min_length=1)
    location: str = ""
    url: str = ""
    source: Source

    def same_posting(self, other: Target) -> bool:
        """Whether `other` is, as far as can be told, the same requisition.

        The same non-empty URL is decisive. Otherwise company and title are
        compared after dropping punctuation, a trailing legal suffix ("Inc.")
        and a parenthetical ("(Summer 2027)"), and a blank location matches
        any: a variant spelling must not reopen a posting already applied to.
        """
        if self.url and other.url and same_url(self.url, other.url):
            return True
        same_location = (
            not self.location
            or not other.location
            or _norm_name(self.location) == _norm_name(other.location)
        )
        return (
            _norm_name(self.company) == _norm_name(other.company)
            and _norm_name(self.title) == _norm_name(other.title)
            and same_location
        )


class Outcome(BaseModel):
    model_config = {"extra": "forbid"}

    kind: OutcomeKind
    occurred_at: datetime
    # The `Application.sent` entry current when this was recorded, so a later
    # refresh cannot change what an outcome is attributed to. `None` for an
    # application recorded before sends were kept.
    sent_index: int | None = Field(default=None, ge=0)

    _aware = field_validator("occurred_at")(_aware)


class Sent(BaseModel):
    """One packet handed to the candidate: its hashes, and what it was built from."""

    model_config = {"extra": "forbid", "frozen": True}

    at: datetime
    resume_sha256: str
    letter_sha256: str | None = None
    answers_sha256: str | None = None
    resume_txt_sha256: str | None = None
    # The template the draft was seeded from, if any.
    based_on: str | None = None
    # Every fact the resume cites, sorted.
    cited_fact_ids: tuple[str, ...] = ()
    role_family: str | None = None

    _aware = field_validator("at")(_aware)


class Application(Target):
    """One application: the target, when, and the hashes of what was sent.

    The top-level hashes name the current packet, which `core.interview`
    checks against. `sent` keeps every packet in order, the first from `apply`
    and one more for each refresh; it is empty for an application recorded
    before it existed, whose sends are unknown rather than guessed.
    """

    submitted_at: datetime
    resume_sha256: str
    letter_sha256: str | None = None
    answers_sha256: str | None = None
    resume_txt_sha256: str | None = None
    sent: list[Sent] = Field(default_factory=list[Sent])
    outcomes: list[Outcome] = Field(default_factory=list[Outcome])

    _aware = field_validator("submitted_at")(_aware)

    @model_validator(mode="after")
    def _outcomes_name_a_send(self) -> Application:
        bad = [
            o for o in self.outcomes if o.sent_index is not None and o.sent_index >= len(self.sent)
        ]
        if bad:
            raise ValueError(f"an outcome is attributed to a send that is not recorded: {bad}")
        times = [s.at for s in self.sent]
        if times != sorted(times) or (times and times[0] < self.submitted_at):
            raise ValueError("sends must be in order, none before the application")
        # When the first send is recorded, every outcome came after it, so
        # each names its send; an unattributed one would vanish from insights.
        if (
            times
            and times[0] == self.submitted_at
            and any(o.sent_index is None for o in self.outcomes)
        ):
            raise ValueError("an outcome of an application with recorded sends names none")
        return self


def load_applications() -> list[Application]:
    """Every recorded application. A missing or empty file is none. Anything
    else that is not a list is refused: read as "no applications", a corrupted
    record would lift the volume rules.

    One fault is read past, with a `RecordMended` warning: sends whose times are out of
    order, which earlier versions could write (`_in_order`). Nothing is written here; the
    next change to the record saves it put right."""
    path = resolve_inside(APPLICATIONS_FILE)
    if not path.exists():
        return []
    try:
        return _parsed(patient(lambda: path.read_text(encoding="utf-8")), path)
    except (OSError, yaml.YAMLError, ValueError, ValidationError) as exc:
        raise ApplyError(f"{path} is not a readable application record: {exc}") from exc


def _parsed(text: str, path: Path) -> list[Application]:
    parsed: object = load_yaml(text)
    if parsed is None and not text.strip():
        return []
    if not isinstance(parsed, list):
        raise ValueError(f"expected a list, found {type(parsed).__name__}")
    # The boundary where this starts trusting the file's shape;
    # `model_validate` is what checks each entry.
    applications: list[Application] = []
    for item in cast("list[object]", parsed):
        try:
            applications.append(Application.model_validate(item))
        except ValidationError:
            mended = _in_order(item)
            if mended is None:
                raise
            warnings.warn(
                f"{path}: the times of the packets for {mended.job_id!r} were out of order. "
                "Every packet stands in the signed ledger as recorded, so each time was moved "
                "up to the one before it where it was earlier, and nothing else was changed. "
                "The next change to your applications saves it so",
                RecordMended,
                stacklevel=3,
            )
            applications.append(mended)
    return applications


_HASHES = ("resume_sha256", "letter_sha256", "answers_sha256", "resume_txt_sha256")


def _in_order(item: object) -> Application | None:
    """The application `item` holds with its sends' times put in order, or None when that is
    not all that is wrong with it.

    The order of the sends themselves is right: each was added at the end, and outcomes name
    them by place. Two refreshes that waited for one lock wrote the times they had started
    at, and a clock can be set back. Each send must also stand in the ledger, signed, with
    the time and the hashes it has here, so that a file changed by hand is not mended."""
    if not isinstance(item, dict):
        return None
    body = cast("dict[str, object]", item)
    sends = body.get("sent")
    if not isinstance(sends, list) or not sends:
        return None
    try:
        sent = [Sent.model_validate(s) for s in cast("list[object]", sends)]
        bare = Application.model_validate({**body, "sent": [], "outcomes": []})
        events = signed_events(bare.job_id)
    except (ValidationError, FinalizeError, OSError, ValueError):
        return None
    signed = iter(events)
    for send in sent:
        if not any(_is_entry_of(send, event) for event in signed):
            return None
    after = bare.submitted_at
    if sent[0].at < after:
        if any(e.get("event") == "apply" and moment(e) == sent[0].at for e in events):
            return None  # it is the application's own send, so `submitted_at` was changed
        # The first send of an application recorded before sends were kept: a refresh, and
        # equal times would make it the application's own.
        after += timedelta(microseconds=1)
    ordered: list[dict[str, object]] = []
    for send in sent:
        after = max(after, send.at)
        ordered.append({**send.model_dump(), "at": after})
    try:
        return Application.model_validate({**body, "sent": ordered})
    except ValidationError:
        return None


def _is_entry_of(send: Sent, event: dict[str, object]) -> bool:
    return (
        event.get("event") in {"apply", "refresh"}
        and moment(event) == send.at
        and all(event.get(name) == getattr(send, name) for name in _HASHES)
    )


def _checked(applications: list[Application]) -> str:
    """The record as it is written, once it has been read back the way `load_applications`
    will: one it would refuse must never replace one it can read."""
    body = yaml.safe_dump([a.model_dump(mode="json") for a in applications], sort_keys=False)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", RecordMended)
            _parsed(body, Path(APPLICATIONS_FILE))
    except (yaml.YAMLError, ValueError, ValidationError, RecordMended) as exc:
        raise ApplyError(
            f"this change would leave an application record that cannot be read ({exc}), so "
            "nothing was changed"
        ) from exc
    return body


def _save(applications: list[Application]) -> None:
    write_private(resolve_inside(APPLICATIONS_FILE), _checked(applications))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_record(path: Path, what: str, fields: tuple[str, ...]) -> dict[str, str]:
    """A gate report's JSON record, with each of `fields` present as a string.
    A missing, unreadable or mistyped record is refused by name."""
    try:
        parsed: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ApplyError(f"cannot read the {what}'s gate record {path.name}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ApplyError(f"the {what}'s gate record {path.name} is not a JSON object")
    record = cast("dict[str, object]", parsed)
    bad = [f for f in fields if not isinstance(record.get(f), str)]
    if bad:
        raise ApplyError(f"the {what}'s gate record {path.name} lacks a text value for {bad}")
    return {f: cast("str", record[f]) for f in fields}


def _check_facts(record: Path, what: str, command: str) -> None:
    """Refuse a record judged against a fact store other than today's.

    A document is known to pass only against the facts it was checked with: a
    fact retired since backs nothing, and the packet would still carry its
    claim. A record that names no store matches only the absence of one.
    """
    judged = cast("dict[str, object]", json.loads(record.read_text(encoding="utf-8"))).get(
        "facts_sha256"
    )
    if judged != facts_sha256():
        raise ApplyError(
            f"the facts have changed since the {what} was checked: run `callback {command}` again"
        )


def judged_resume(draft: Path, *, accept_warnings: bool) -> Path:
    """The draft's resume PDF, once its report says these bytes passed against today's facts."""
    report_path = draft / "report.json"
    resume = draft / "resume.pdf"
    if not report_path.is_file() or not resume.is_file():
        raise ApplyError(f"no built resume in {draft}: run `callback build` first")
    report = _read_record(report_path, "resume", ("verdict", "pdf_sha256", "doc_sha256"))
    verdict = report["verdict"]
    if verdict == "warn" and not accept_warnings:
        raise ApplyError("the resume's gates returned warn; read report.md, then accept warnings")
    if verdict not in {"pass", "warn"}:
        raise ApplyError(f"the resume did not pass its gates (verdict {verdict!r})")
    if _sha256(resume) != report["pdf_sha256"]:
        raise ApplyError("resume.pdf has changed since it was gated: run `callback build` again")
    document = draft / "resume.yaml"
    if not document.is_file() or _sha256(document) != report["doc_sha256"]:
        # The packet's plain text and form fields come from this file.
        raise ApplyError("resume.yaml has changed since it was gated: run `callback build` again")
    _check_facts(report_path, "resume", "build")
    return resume


def _check_draft(draft: Path, *, accept_warnings: bool) -> tuple[Path, Path | None]:
    """The resume and letter PDFs to send, once their reports say they may be."""
    resume = judged_resume(draft, accept_warnings=accept_warnings)
    letter = draft / "cover-letter.pdf"
    if not letter.is_file():
        return resume, None
    letter_record = _read_record(
        draft / "letter-report.json", "cover letter", ("verdict", "pdf_sha256")
    )
    if letter_record["verdict"] != "pass":
        raise ApplyError("the cover letter did not pass its checks: run `callback letter` again")
    if _sha256(letter) != letter_record["pdf_sha256"]:
        raise ApplyError(
            "cover-letter.pdf has changed since it was checked: run `callback letter` again"
        )
    _check_facts(draft / "letter-report.json", "cover letter", "letter")
    return resume, letter


def _check_answers(draft: Path) -> str | None:
    """The form answers to include, if there are any, once their record says they may be."""
    path = draft / "answers.md"
    if not path.is_file():
        return None
    record = _read_record(draft / "answers-report.json", "form answers", ("verdict", "sha256"))
    if record["verdict"] != "pass":
        raise ApplyError("the form answers did not pass their checks: run `callback answers` again")
    text = path.read_text(encoding="utf-8")
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != record["sha256"]:
        raise ApplyError(
            "answers.md has changed since it was checked: run `callback answers` again"
        )
    _check_facts(draft / "answers-report.json", "form answers", "answers")
    return text


def _check_volume(target: Target, existing: list[Application], now: datetime) -> None:
    for prior in existing:
        if prior.job_id == target.job_id:
            raise ApplyError(
                f"already applied to {target.job_id!r} on {prior.submitted_at:%Y-%m-%d}"
            )
        if prior.same_posting(target) and now - prior.submitted_at < REAPPLY_WINDOW:
            raise ApplyError(
                f"applied to {prior.company} / {prior.title} on {prior.submitted_at:%Y-%m-%d} "
                f"as {prior.job_id!r}; the same posting may not be re-applied to within 90 days"
            )
    recent = [a for a in existing if now - a.submitted_at < timedelta(days=1)]
    if len(recent) >= MAX_PER_DAY:
        raise ApplyError(
            f"{len(recent)} applications in the last 24 hours; the limit is {MAX_PER_DAY}"
        )


def _based_on(draft: Path) -> str | None:
    """The template the draft was seeded from, or `None` when there is no stamp."""
    path = draft / ORIGIN
    if not path.is_file():
        return None
    try:
        parsed: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ApplyError(f"cannot read the draft's {ORIGIN}: {exc}") from exc
    name = cast("dict[str, object]", parsed).get("template") if isinstance(parsed, dict) else None
    if not isinstance(name, str):
        raise ApplyError(f"the draft's {ORIGIN} names no template")
    return name


def _cited(doc: ResumeDoc) -> tuple[str, ...]:
    headers = {fid for _, entry in doc.entries() for fid in entry.sources}
    lines = {fid for _, line in doc.statements() for fid in line.sources}
    return tuple(sorted(headers | lines))


def _role_family(requested: str | None, prior: Application | None) -> str | None:
    """The role family to record: the one asked for, checked against the
    candidate's list, or on a refresh the one the application already had."""
    from core.notes import NoteError, role_families

    if requested is None:
        return prior.sent[-1].role_family if prior is not None and prior.sent else None
    try:
        known = role_families()
    except NoteError as exc:
        raise ApplyError(str(exc)) from exc
    if requested not in known:
        listed = ", ".join(known) or "none yet"
        raise ApplyError(
            f"{requested!r} is not one of your role families ({listed}); "
            "add it with `callback notes families --set`"
        )
    return requested


def _open_in(folder: Path) -> Path:
    """The file in `folder` that another program has open, or `folder` if none says so.

    Windows refuses to rename such a file, to its own name too."""
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        try:
            os.rename(path, path)  # noqa: PTH104 -- nothing moves; only the refusal is wanted
        except PermissionError:
            return path
        except OSError:
            continue
    return folder


def _set_aside(packet: Path) -> Path | None:
    """Move the packet that is there out of the way, whole, and return where it went."""
    if not packet.exists():
        return None
    aside = packet.with_name(f".packet.{secrets.token_hex(8)}")
    try:
        patient(lambda: packet.rename(aside))
    except PermissionError as exc:
        if os.name != "nt":
            raise
        raise ApplyError(
            f"{_open_in(packet)} is open in another program, so the packet cannot be replaced. "
            "Nothing was changed. Close it there, then run this again"
        ) from exc
    return aside


def _whole(packet: Path, application: Application) -> bool:
    """Whether `packet` holds, byte for byte, what `application` says was handed over last."""
    names = ("resume.pdf", "cover-letter.pdf", "answers.md", "resume.txt")
    return all(
        expected is None or ((packet / name).is_file() and _sha256(packet / name) == expected)
        for name, expected in zip(
            names, (getattr(application, field) for field in _HASHES), strict=True
        )
    )


def _put_back(job_id: str) -> None:
    """Put the job's packet in its place again, if a process killed while it replaced the
    packet left none there: the one the record names, else the one that was moved aside."""
    job_dir = resolve_inside(f"outputs/{job_id}")
    packet = job_dir / "packet"
    aside = sorted(job_dir.glob(".packet.*"))
    if packet.exists() or not aside:
        return
    application = next((a for a in load_applications() if a.job_id == job_id), None)
    left = [*sorted(job_dir.glob(".staging.*")), *aside]
    found = next((d for d in left if application is not None and _whole(d, application)), None)
    if found is None and len(aside) == 1:
        found = aside[0]
    if found is not None:
        back = found
        patient(lambda: back.rename(packet))


def restore_packet(job_id: str) -> None:
    """`_put_back` for a command that is about to read the packet."""
    job_dir = resolve_inside(f"outputs/{job_id}")
    if (job_dir / "packet").exists() or not any(job_dir.glob(".packet.*")):
        return
    with job_lock(job_id), record_lock():
        _put_back(job_id)


def _clear_leftovers(job_dir: Path, application: Application) -> None:
    """Remove the packet that was replaced, and what killed processes left beside it. Under
    the job's lock nothing else is using them; without a whole packet they are kept."""
    if not _whole(job_dir / "packet", application):
        return
    for name in (".packet.*", ".staging.*"):
        for left in job_dir.glob(name):
            discard_dir(left)


def apply(
    target: Target,
    *,
    now: datetime,
    accept_warnings: bool = False,
    refresh: bool = False,
    role_family: str | None = None,
) -> Path:
    """Build the application packet for `target` and record the application.

    With `refresh`, rebuild the packet for a job already recorded, under the
    same gate and hash checks. The record keeps its original date and is not
    counted again. Its top-level hashes change to name the new packet, which is
    appended to `sent`; earlier sends and their outcomes stay as they were.

    `role_family` must be one of the candidate's role families in
    `notes.yaml`; on a refresh, leaving it out keeps the one already recorded.

    Returns the packet directory. Raises `ApplyError`, with no packet and no
    record written, when the draft is not ready, a volume rule refuses it, the
    ledger cannot take the entry or the packet there is can't be replaced. Whatever
    fails, the packet and the record are both the old ones or both the new ones.
    """
    _aware(now)
    with job_lock(target.job_id), record_lock():
        _put_back(target.job_id)
        return _apply(
            target,
            now=now,
            accept_warnings=accept_warnings,
            refresh=refresh,
            role_family=role_family,
        )


def _after(application: Application, now: datetime) -> datetime:
    """`now`, or the time of the last thing recorded about `application` when that is later:
    see `core.finalize.not_before`."""
    try:
        now = not_before(application.job_id, now)
    except (FinalizeError, OSError, ValueError) as exc:
        raise ApplyError(f"cannot record the application in the ledger: {exc}") from exc
    if application.sent:
        return max(now, application.sent[-1].at)
    # Its own time would make this the first send, which nobody recorded.
    return max(now, application.submitted_at + timedelta(microseconds=1))


def _apply(
    target: Target,
    *,
    now: datetime,
    accept_warnings: bool,
    refresh: bool,
    role_family: str | None,
) -> Path:
    draft = resolve_inside(f"outputs/{target.job_id}/draft")
    resume, letter = _check_draft(draft, accept_warnings=accept_warnings)
    answers = _check_answers(draft)
    recorded = existing = load_applications()
    prior = next((a for a in existing if a.job_id == target.job_id), None)
    if refresh:
        if prior is None:
            raise ApplyError(f"no application recorded for {target.job_id!r} to refresh")
        existing = [a for a in existing if a.job_id != target.job_id]
        now = _after(prior, now)
    else:
        _check_volume(target, existing, now)
    try:
        doc = parse_doc((draft / "resume.yaml").read_bytes(), origin=draft / "resume.yaml")
    except (DocumentError, OSError) as exc:
        raise ApplyError(f"cannot read the job's resume document: {exc}") from exc
    family = _role_family(role_family, prior)
    based_on = _based_on(draft)

    # Built in a staging directory and moved into place only once the record
    # is saved: the volume rules would not count a packet with no record. The packet
    # that is there is moved aside before that, since it is the step an open PDF refuses.
    job_dir = private_dir(f"outputs/{target.job_id}")
    packet = job_dir / "packet"
    staging = staging_dir(job_dir)
    aside: Path | None = None
    saved = False
    try:
        write_private_bytes(staging / "resume.pdf", resume.read_bytes())
        if letter is not None:
            write_private_bytes(staging / "cover-letter.pdf", letter.read_bytes())
            # `callback letter` holds no lock, so it may have made another one since the check.
            now_judged = _read_record(
                draft / "letter-report.json", "cover letter", ("verdict", "pdf_sha256")
            )
            staged = {"verdict": "pass", "pdf_sha256": _sha256(staging / "cover-letter.pdf")}
            if now_judged != staged:
                raise ApplyError("the cover letter was made again just now: run this again")
        if answers is not None:
            write_private(staging / "answers.md", answers)
        write_private(staging / "resume.txt", to_text(doc))
        identity = doc.identity
        fields = {
            "name": identity.name,
            "email": identity.email,
            "phone": identity.phone,
            "location": identity.location,
            "links": identity.links,
        }
        write_private(staging / "fields.json", json.dumps(fields, indent=2) + "\n")
        hashes: dict[str, str | None] = {
            "resume_sha256": _sha256(staging / "resume.pdf"),
            "letter_sha256": _sha256(staging / "cover-letter.pdf") if letter else None,
            "answers_sha256": _sha256(staging / "answers.md") if answers is not None else None,
            "resume_txt_sha256": _sha256(staging / "resume.txt"),
        }
        sent = Sent.model_validate(
            {
                "at": now,
                **hashes,
                "based_on": based_on,
                "cited_fact_ids": _cited(doc),
                "role_family": family,
            }
        )
        if refresh and prior is not None:
            record = prior.model_copy(update={**hashes, "sent": [*prior.sent, sent]})
        else:
            record = Application.model_validate(
                {**target.model_dump(), "submitted_at": now, **hashes, "sent": [sent]}
            )
        # Before the ledger too: what it signs should be what the record then says.
        _checked([*existing, record])
        aside = _set_aside(packet)
        # The ledger first: an entry for an application whose record then failed
        # to save is visible, where a saved record with no entry would not be.
        try:
            record_event(
                {
                    "event": "refresh" if refresh else "apply",
                    "job_id": target.job_id,
                    "at": now.isoformat(),
                    **hashes,
                }
            )
        except (FinalizeError, OSError, ValueError, KeyError) as exc:
            raise ApplyError(f"cannot record the application in the ledger: {exc}") from exc
        _save([*existing, record])
        saved = True
        patient(lambda: staging.rename(packet))
    except BaseException:
        discard_dir(staging)
        if saved:
            _save(recorded)
        if aside is not None:
            old = aside
            patient(lambda: old.rename(packet))
        raise
    _clear_leftovers(job_dir, record)
    return packet


def void_application(job_id: str, *, now: datetime) -> None:
    """Remove the record of an application that was never submitted.

    `apply` records the packet when it is handed over, before the candidate
    submits it, so a posting that closes in between leaves a record of an
    application nobody received. Marked `withdrew`, it would still count in the
    funnel and the volume rules; removed, it counts in neither. The ledger keeps
    the `apply` entry and gains a `void` one.

    Refused once any outcome but `withdrew` is recorded: a reply, or
    `ghosted`, means it was submitted. `withdrew` is allowed because older
    records use it for an application never sent. Nothing else can tell a
    submitted application with no reply from an unsent one, so the candidate's
    word decides.
    """
    _aware(now)
    with record_lock():
        _void(job_id, now=now)


def _void(job_id: str, *, now: datetime) -> None:
    applications = load_applications()
    match = [a for a in applications if a.job_id == job_id]
    if not match:
        raise ApplyError(f"no application recorded for {job_id!r}")
    if any(o.kind != "withdrew" for o in match[0].outcomes):
        raise ApplyError(
            f"{job_id!r} has a recorded outcome, so it was submitted; use `outcome withdrew`"
        )
    left = [a for a in applications if a.job_id != job_id]
    _checked(left)
    now = _after(match[0], now)
    try:
        record_event({"event": "void", "job_id": job_id, "at": now.isoformat()})
    except (FinalizeError, OSError, ValueError, KeyError) as exc:
        raise ApplyError(f"cannot record the void in the ledger: {exc}") from exc
    try:
        _save(left)
    except OSError as exc:
        raise ApplyError(
            f"the ledger records the void but the record could not be removed: {exc}; "
            "run `callback void` again"
        ) from exc


def record_outcome(job_id: str, kind: OutcomeKind, *, now: datetime) -> None:
    """Record what happened to the application for `job_id`, never dated before the packet it
    answers or the outcome before it."""
    _aware(now)
    with record_lock():
        applications = load_applications()
        for application in applications:
            if application.job_id == job_id:
                index = len(application.sent) - 1 if application.sent else None
                before = [application.submitted_at]
                before += [s.at for s in application.sent[-1:]]
                before += [o.occurred_at for o in application.outcomes[-1:]]
                at = max(now, *before)
                application.outcomes.append(Outcome(kind=kind, occurred_at=at, sent_index=index))
                _save(applications)
                return
    raise ApplyError(f"no application recorded for {job_id!r}")
