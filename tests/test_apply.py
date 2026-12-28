from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from core.apply import (
    ApplyError,
    Target,
    apply,
    load_applications,
    record_outcome,
    restore_packet,
    same_url,
    void_application,
)
from core.finalize import record_event, verify_ledger
from core.paths import ensure_home
from tests._platform import WINDOWS, expected_mode, mode_of

NOW = datetime(2026, 10, 1, 15, 0, tzinfo=UTC)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    return ensure_home()


def _built(home: Path, job: str, *, verdict: str = "pass", letter: str | None = None) -> None:
    """A draft as `callback build` (and optionally `callback letter`) leaves it."""
    draft = home / "outputs" / job / "draft"
    draft.mkdir(parents=True)
    pdf = b"%PDF-1.7 resume for " + job.encode()
    (draft / "resume.pdf").write_bytes(pdf)
    (draft / "resume.yaml").write_text(
        "identity: {name: Dana Vex, email: dana@example.com, "
        "links: [github.com/dana-vex-example]}\n"
        "sections:\n- title: Skills\n  skills: [Python]\n",
        encoding="utf-8",
    )
    doc = (draft / "resume.yaml").read_bytes()
    record = {
        "verdict": verdict,
        "pdf_sha256": hashlib.sha256(pdf).hexdigest(),
        "doc_sha256": hashlib.sha256(doc).hexdigest(),
    }
    (draft / "report.json").write_text(json.dumps(record), encoding="utf-8")
    if letter is not None:
        letter_pdf = b"%PDF-1.7 letter"
        (draft / "cover-letter.pdf").write_bytes(letter_pdf)
        letter_record = {
            "verdict": letter.lower(),
            "pdf_sha256": hashlib.sha256(letter_pdf).hexdigest(),
        }
        (draft / "letter-report.json").write_text(json.dumps(letter_record), encoding="utf-8")


def _target(job: str = "acme-ml", **kw: str) -> Target:
    body = {
        "job_id": job,
        "company": "Acme Robotics",
        "title": "Machine Learning Intern",
        "location": "Boston, MA",
        "url": "https://boards.greenhouse.io/acme/jobs/1",
        "source": "greenhouse",
    }
    body.update(kw)
    return Target.model_validate(body)


def test_a_passing_draft_becomes_a_packet_and_a_record(home: Path) -> None:
    _built(home, "acme-ml", letter="PASS")
    packet = apply(_target(), now=NOW)

    assert sorted(p.name for p in packet.iterdir()) == [
        "cover-letter.pdf",
        "fields.json",
        "resume.pdf",
        "resume.txt",
    ]
    for p in packet.iterdir():
        assert mode_of(p) == expected_mode(p, 0o600), p.name
    fields = json.loads((packet / "fields.json").read_text())
    assert fields["name"] == "Dana Vex" and fields["links"] == ["github.com/dana-vex-example"]

    (record,) = load_applications()
    assert record.job_id == "acme-ml" and record.source == "greenhouse"
    pdf = (home / "outputs" / "acme-ml" / "draft" / "resume.pdf").read_bytes()
    assert record.resume_sha256 == hashlib.sha256(pdf).hexdigest()
    assert record.letter_sha256 is not None
    assert record.submitted_at == NOW


def test_a_draft_that_failed_its_gates_is_refused(home: Path) -> None:
    _built(home, "acme-ml", verdict="fail")
    with pytest.raises(ApplyError, match="did not pass"):
        apply(_target(), now=NOW)
    assert load_applications() == []


def test_a_warning_needs_an_explicit_acceptance(home: Path) -> None:
    _built(home, "acme-ml", verdict="warn")
    with pytest.raises(ApplyError, match="warn"):
        apply(_target(), now=NOW)
    apply(_target(), now=NOW, accept_warnings=True)
    assert len(load_applications()) == 1


def test_a_failed_cover_letter_is_refused(home: Path) -> None:
    _built(home, "acme-ml", letter="FAIL")
    with pytest.raises(ApplyError, match="cover letter"):
        apply(_target(), now=NOW)


def test_a_pdf_changed_since_it_was_gated_is_refused(home: Path) -> None:
    """The report names the bytes it judged. Mutation: skip the hash check."""
    _built(home, "acme-ml")
    (home / "outputs" / "acme-ml" / "draft" / "resume.pdf").write_bytes(b"%PDF-1.7 edited")
    with pytest.raises(ApplyError, match="changed since"):
        apply(_target(), now=NOW)


def test_the_same_job_is_never_applied_to_twice(home: Path) -> None:
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    with pytest.raises(ApplyError, match="already applied"):
        apply(_target(), now=NOW + timedelta(days=200))


def test_the_same_posting_under_another_job_id_is_refused_within_90_days(home: Path) -> None:
    _built(home, "acme-ml")
    _built(home, "acme-ml-2")
    apply(_target(), now=NOW)
    with pytest.raises(ApplyError, match="90 days"):
        apply(_target("acme-ml-2", title="machine learning intern"), now=NOW + timedelta(days=89))
    apply(_target("acme-ml-2"), now=NOW + timedelta(days=91))


def test_more_than_ten_applications_in_a_day_is_refused(home: Path) -> None:
    for n in range(11):
        _built(home, f"job-{n}")
    for n in range(10):
        apply(
            _target(f"job-{n}", company=f"Company {n}", url=f"https://x.test/{n}"),
            now=NOW + timedelta(minutes=n),
        )
    with pytest.raises(ApplyError, match="10 applications"):
        apply(
            _target("job-10", company="Company 10", url="https://x.test/10"),
            now=NOW + timedelta(hours=2),
        )
    # A day later the window has moved.
    apply(
        _target("job-10", company="Company 10", url="https://x.test/10"),
        now=NOW + timedelta(days=1, minutes=1),
    )


def test_an_outcome_is_recorded_against_its_application(home: Path) -> None:
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    record_outcome("acme-ml", "interview", now=NOW + timedelta(days=7))
    (record,) = load_applications()
    assert [(o.kind, o.occurred_at) for o in record.outcomes] == [
        ("interview", NOW + timedelta(days=7))
    ]
    with pytest.raises(ApplyError, match="no application"):
        record_outcome("never-applied", "offer", now=NOW)


def test_an_application_never_submitted_can_be_voided(home: Path) -> None:
    """Voided, it leaves the record and stops counting toward the volume rules,
    and the ledger says so. Mutation: skip the save -- the record stays."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    assert [a.job_id for a in load_applications()] == ["acme-ml"]

    void_application("acme-ml", now=NOW + timedelta(hours=1))

    assert load_applications() == []
    ledger = (home / "ledger.log").read_text().splitlines()
    assert [json.loads(line)["event"] for line in ledger][-2:] == ["apply", "void"]
    apply(_target(), now=NOW + timedelta(hours=2))  # the same job is no longer a duplicate


def test_a_void_onto_a_ledger_cut_short_is_refused_and_keeps_the_record(home: Path) -> None:
    """The ledger refuses to sign over a cut; `void` reports that as an
    `ApplyError` and leaves the application record in place, so nothing is
    removed that the ledger did not record removing."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    _built(home, "other")
    apply(_target("other", company="Other Co", url=""), now=NOW)
    ledger = home / "ledger.log"
    ledger.chmod(0o644)
    ledger.write_text(ledger.read_text().splitlines()[0] + "\n")
    with pytest.raises(ApplyError, match="ledger does not verify"):
        void_application("acme-ml", now=NOW + timedelta(hours=1))
    assert sorted(a.job_id for a in load_applications()) == ["acme-ml", "other"]


def test_the_cli_says_a_void_happened(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A void that succeeds silently reads the same as one that never ran.
    Mutation: drop the confirmation -- stdout is empty."""
    from core.cli import main

    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    capsys.readouterr()
    assert main(["void", "acme-ml"]) == 0
    assert capsys.readouterr().out == "voided acme-ml: its application record is removed\n"
    assert main(["void", "acme-ml"]) == 3
    assert capsys.readouterr().out == ""


def test_an_application_marked_withdrew_can_still_be_voided(home: Path) -> None:
    """`withdrew` was the only way to mark an unsent application before `void`.
    Mutation: refuse on any outcome -- this fails."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    record_outcome("acme-ml", "withdrew", now=NOW + timedelta(hours=1))
    void_application("acme-ml", now=NOW + timedelta(hours=2))
    assert load_applications() == []


def test_an_application_with_an_outcome_cannot_be_voided(home: Path) -> None:
    """Mutation: drop the outcome check -- a replied-to application vanishes."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    record_outcome("acme-ml", "viewed", now=NOW + timedelta(days=1))
    with pytest.raises(ApplyError, match="was submitted"):
        void_application("acme-ml", now=NOW + timedelta(days=2))
    assert [a.job_id for a in load_applications()] == ["acme-ml"]
    with pytest.raises(ApplyError, match="no application"):
        void_application("never-applied", now=NOW)
    from core.cli import main

    assert main(["void", "acme-ml"]) == 3


def test_a_void_whose_save_fails_says_so(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutation: let the OSError escape `_save` -- `void_application` must wrap it
    into an `ApplyError` naming the ledger rather than let it propagate."""
    import core.apply

    _built(home, "acme-ml")
    apply(_target(), now=NOW)

    def full(_applications: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(core.apply, "_save", full)
    with pytest.raises(ApplyError, match="ledger records the void"):
        void_application("acme-ml", now=NOW + timedelta(hours=1))
    with pytest.raises(ValueError, match="timezone"):
        void_application("acme-ml", now=datetime(2026, 10, 1, 18, 0))  # noqa: DTZ001


def test_a_source_must_be_one_of_the_known_channels() -> None:
    with pytest.raises(ValueError, match="source"):
        _target(source="scraper")


def test_the_cli_builds_a_packet_and_says_it_does_not_submit(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from core.cli import main

    _built(home, "acme-ml")
    args = ["apply", "acme-ml", "--company", "Acme Robotics", "--title", "ML Intern"]
    assert main([*args, "--source", "greenhouse", "--url", "https://x.test/1"]) == 0
    out = capsys.readouterr().out
    assert "does not submit" in out and "https://x.test/1" in out
    assert main([*args, "--source", "greenhouse"]) == 3
    assert "already applied" in capsys.readouterr().err
    assert main(["outcome", "acme-ml", "interview"]) == 0
    assert "recorded interview for acme-ml" in capsys.readouterr().out
    assert main(["applications"]) == 0
    assert "interview" in capsys.readouterr().out


def test_a_cover_letter_changed_since_it_was_checked_is_refused(home: Path) -> None:
    """Mutation: skip the letter's hash check -- this test fails."""
    _built(home, "acme-ml", letter="PASS")
    (home / "outputs" / "acme-ml" / "draft" / "cover-letter.pdf").write_bytes(b"%PDF edited")
    with pytest.raises(ApplyError, match=r"cover-letter\.pdf has changed"):
        apply(_target(), now=NOW)


@pytest.mark.parametrize("body", ["", "not json", "[]"])
def test_an_unreadable_gate_record_is_refused(home: Path, body: str) -> None:
    _built(home, "acme-ml")
    (home / "outputs" / "acme-ml" / "draft" / "report.json").write_text(body, encoding="utf-8")
    with pytest.raises(ApplyError, match="gate record"):
        apply(_target(), now=NOW)


def test_a_resume_document_edited_since_it_was_gated_is_refused(home: Path) -> None:
    """The packet's plain text and form fields come from resume.yaml, so it
    must be the document that was gated. Mutation: skip the check -- fails."""
    _built(home, "acme-ml")
    doc = home / "outputs" / "acme-ml" / "draft" / "resume.yaml"
    doc.write_text(doc.read_text().replace("dana@example.com", "other@evil.test"))
    with pytest.raises(ApplyError, match=r"resume\.yaml has changed"):
        apply(_target(), now=NOW)


@pytest.mark.parametrize(
    "variant",
    [
        # Each carries its own URL, so only the name rule under test can match it.
        {"company": "Acme Robotics, Inc.", "url": "https://x.test/a"},
        {"company": "Acme Robotics.", "url": "https://x.test/b"},
        {"location": "", "url": "https://x.test/c"},
        {"title": "Machine Learning Intern (Summer 2027)", "url": "https://x.test/d"},
        {"company": "Different Name", "url": "https://boards.greenhouse.io/acme/jobs/1"},
    ],
)
def test_a_near_duplicate_posting_is_refused_within_90_days(
    home: Path, variant: dict[str, str]
) -> None:
    _built(home, "acme-ml")
    _built(home, "acme-ml-2")
    apply(_target(), now=NOW)
    with pytest.raises(ApplyError, match="90 days"):
        apply(_target("acme-ml-2", **variant), now=NOW + timedelta(days=1))


@pytest.mark.parametrize(
    "url",
    [
        "http://boards.greenhouse.io/acme/jobs/1",
        "https://boards.greenhouse.io/acme/Jobs/1",
        "https://boards.greenhouse.io/acme/jobs/1//",
        "https://boards.greenhouse.io/acme/jobs/1#apply",
    ],
)
def test_a_variant_spelling_of_the_url_is_the_same_posting(url: str) -> None:
    """Under another company name, so only the URL can match. Mutation:
    compare by the stored normal form -- http and https are two postings."""
    stored = _target()
    variant = _target("acme-ml-2", company="Different Name", url=url)
    assert not stored.same_posting(variant.model_copy(update={"url": ""}))  # premise
    assert stored.same_posting(variant)


def test_another_greenhouse_job_on_the_same_page_is_another_posting() -> None:
    page = "https://boards.greenhouse.io/embed/job_app?gh_jid="
    first = _target(company="Different Name", url=f"{page}1")
    assert not _target(url=f"{page}2").same_posting(first)


def test_a_failed_record_save_leaves_no_packet_behind(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A packet with no record is one the volume rules never hear about."""
    import core.apply

    _built(home, "acme-ml")

    def full(_applications: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(core.apply, "_save", full)
    with pytest.raises(OSError, match="disk full"):
        apply(_target(), now=NOW)
    job = home / "outputs" / "acme-ml"
    assert sorted(p.name for p in job.iterdir()) == ["draft"]


def test_a_stale_packet_is_replaced_whole(home: Path) -> None:
    _built(home, "acme-ml")
    stale = home / "outputs" / "acme-ml" / "packet" / "old" / "leftover.pdf"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    packet = apply(_target(), now=NOW)
    assert "old" not in {p.name for p in packet.iterdir()}


@pytest.mark.parametrize("body", ["{}", "~", "0", "false", "''", "{a: 1}"])
def test_an_application_record_that_is_not_a_list_is_refused(home: Path, body: str) -> None:
    (home / "applications.yaml").write_text(body, encoding="utf-8")
    with pytest.raises(ApplyError, match="not a readable application record"):
        load_applications()


@pytest.mark.parametrize(
    "record",
    [{"verdict": "pass"}, {"verdict": ["pass"], "pdf_sha256": "x", "doc_sha256": "y"}],
)
def test_a_gate_record_missing_or_mistyping_a_field_is_named(
    home: Path, record: dict[str, object]
) -> None:
    _built(home, "acme-ml")
    (home / "outputs" / "acme-ml" / "draft" / "report.json").write_text(json.dumps(record))
    with pytest.raises(ApplyError, match="gate record"):
        apply(_target(), now=NOW)


def test_refreshing_a_packet_rebuilds_it_without_counting_a_new_application(home: Path) -> None:
    """Mutation: let refresh append a second record -- this test fails."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    draft = home / "outputs" / "acme-ml" / "draft"
    improved = b"%PDF-1.7 improved resume"
    (draft / "resume.pdf").write_bytes(improved)
    record = json.loads((draft / "report.json").read_text())
    record["pdf_sha256"] = hashlib.sha256(improved).hexdigest()
    (draft / "report.json").write_text(json.dumps(record))

    packet = apply(_target(), now=NOW + timedelta(hours=1), refresh=True)
    assert (packet / "resume.pdf").read_bytes() == improved
    (only,) = load_applications()
    assert only.submitted_at == NOW
    assert only.resume_sha256 == hashlib.sha256(improved).hexdigest()


def test_refresh_still_requires_a_gated_draft_and_a_prior_record(home: Path) -> None:
    _built(home, "acme-ml")
    with pytest.raises(ApplyError, match="to refresh"):
        apply(_target(), now=NOW, refresh=True)
    apply(_target(), now=NOW)
    (home / "outputs" / "acme-ml" / "draft" / "resume.pdf").write_bytes(b"%PDF tampered")
    with pytest.raises(ApplyError, match="changed since"):
        apply(_target(), now=NOW, refresh=True)


@pytest.mark.parametrize("state", ["pass", "fail", "edited"])
def test_form_answers_join_the_packet_only_when_checked_and_unchanged(
    home: Path, state: str
) -> None:
    """Mutation: skip the answers' hash check -- the edited case is packed."""
    _built(home, "acme-ml")
    draft = home / "outputs" / "acme-ml" / "draft"
    text = "# answers\n\nWhy us? Because.\n"
    (draft / "answers.md").write_text(text, encoding="utf-8")
    record = {
        "verdict": "fail" if state == "fail" else "pass",
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
    }
    (draft / "answers-report.json").write_text(json.dumps(record), encoding="utf-8")
    if state == "edited":
        (draft / "answers.md").write_text(text + "Also I founded a company.\n", encoding="utf-8")
    if state == "pass":
        packet = apply(_target(), now=NOW)
        assert (packet / "answers.md").read_text() == text
    else:
        with pytest.raises(ApplyError, match="answers"):
            apply(_target(), now=NOW)


def test_an_application_the_ledger_cannot_record_is_not_saved(home: Path) -> None:
    """The ledger is written before the record, so a saved application always
    has its entry. Mutation: save first -- the record survives the failure."""
    _built(home, "acme-ml")
    (home / "ledger.log").write_text("not json\n", encoding="utf-8")
    with pytest.raises(ApplyError, match="ledger"):
        apply(_target(), now=NOW)
    assert load_applications() == []
    assert not (home / "outputs" / "acme-ml" / "packet").exists()


def _judged_against(home: Path, record: Path, store: bytes | None) -> None:
    """Rewrite `record` as one judged against a fact store holding `store`."""
    body = json.loads(record.read_text(encoding="utf-8"))
    body["facts_sha256"] = None if store is None else hashlib.sha256(store).hexdigest()
    record.write_text(json.dumps(body), encoding="utf-8")


@pytest.mark.parametrize("which", ["resume", "cover letter", "form answers"])
def test_a_draft_judged_against_facts_that_have_since_changed_is_refused(
    home: Path, which: str
) -> None:
    """A fact retired after the build backs nothing, and the report that
    passed the document was written while it still did."""
    _built(home, "acme-ml", letter="PASS")
    draft = home / "outputs" / "acme-ml" / "draft"
    text = "# answers\n\nWhy us? Because.\n"
    (draft / "answers.md").write_text(text, encoding="utf-8")
    answers = {"verdict": "pass", "sha256": hashlib.sha256(text.encode()).hexdigest()}
    (draft / "answers-report.json").write_text(json.dumps(answers), encoding="utf-8")
    records = {
        "resume": draft / "report.json",
        "cover letter": draft / "letter-report.json",
        "form answers": draft / "answers-report.json",
    }
    then, now = b"queue: {text: in use}\n", b"queue: {text: in use, retired_on: 2026-09-29}\n"
    for record in records.values():
        _judged_against(home, record, then)
    (home / "facts.yaml").write_bytes(then)
    packet = apply(_target(), now=NOW)
    assert (packet / "answers.md").is_file(), "premise: unchanged facts are accepted"

    (home / "facts.yaml").write_bytes(now)
    for name, record in records.items():
        _judged_against(home, record, then if name == which else now)

    with pytest.raises(ApplyError, match=f"the facts have changed since the {which} was"):
        apply(_target(), now=NOW, refresh=True)


def test_a_record_that_names_no_facts_is_refused_once_there_are_facts(home: Path) -> None:
    _built(home, "acme-ml")
    (home / "facts.yaml").write_bytes(b"queue: {text: in use}\n")

    with pytest.raises(ApplyError, match="the facts have changed since the resume was"):
        apply(_target(), now=NOW)


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("https://jobs.example.com/#/job/123", "https://jobs.example.com/#/job/456", False),
        ("https://jobs.example.com/#/job/123", "http://JOBS.example.com/#/job/123/", True),
        ("https://example.com/jobs/1#apply", "https://example.com/jobs/1", True),
    ],
)
def test_a_route_fragment_tells_postings_apart(a: str, b: str, same: bool) -> None:
    """A single-page board routes by fragment, so `#/job/123` and `#/job/456`
    are two postings, while an anchor (`#apply`) is still the same page."""
    assert same_url(a, b) is same


# --- a refresh that cannot finish ---------------------------------------------------------


def _all_of(home: Path) -> dict[str, bytes]:
    """The record, the ledger and every job's documents. The locks hold nothing."""
    return {
        p.relative_to(home).as_posix(): p.read_bytes()
        for p in home.rglob("*")
        if p.is_file() and p.suffix != ".lock"
    }


def _rebuilt(home: Path, job: str) -> bytes:
    draft = home / "outputs" / job / "draft"
    pdf = b"%PDF-1.7 a better resume"
    (draft / "resume.pdf").write_bytes(pdf)
    record = json.loads((draft / "report.json").read_text())
    record["pdf_sha256"] = hashlib.sha256(pdf).hexdigest()
    (draft / "report.json").write_text(json.dumps(record))
    return pdf


def test_a_refresh_with_the_old_pdf_open_changes_all_or_nothing(home: Path) -> None:
    """Windows moves no folder with an open file in it; the other systems do. Mutation: save
    the record before the old packet is moved -- the record names a packet that is not there."""
    _built(home, "acme-ml")
    packet = apply(_target(), now=NOW)
    better = _rebuilt(home, "acme-ml")
    before = _all_of(home)
    later = NOW + timedelta(hours=1)

    with (packet / "resume.pdf").open("rb"):
        if WINDOWS:
            with pytest.raises(ApplyError, match=r"resume\.pdf is open in another program"):
                apply(_target(), now=later, refresh=True)
            assert _all_of(home) == before
        else:
            apply(_target(), now=later, refresh=True)
    if WINDOWS:
        apply(_target(), now=later, refresh=True)

    assert (packet / "resume.pdf").read_bytes() == better
    assert load_applications()[0].resume_sha256 == hashlib.sha256(better).hexdigest()
    assert sorted(p.name for p in packet.parent.iterdir()) == ["draft", "packet"]


@pytest.mark.parametrize("step", ["_save", "record_event", "move"])
def test_a_refresh_that_fails_leaves_the_old_packet_and_record(
    home: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    import core.apply

    _built(home, "acme-ml")
    packet = apply(_target(), now=NOW)
    _rebuilt(home, "acme-ml")
    old = {p.name: p.read_bytes() for p in packet.iterdir()}
    record = (home / "applications.yaml").read_bytes()
    real_rename = Path.rename

    def fail(*_: object) -> None:
        raise OSError(28, "No space left on device")

    def rename(path: Path, to: Path) -> Path:
        if path.name.startswith(".staging"):
            fail()
        return real_rename(path, to)

    with monkeypatch.context() as broken:
        if step == "move":
            broken.setattr(Path, "rename", rename)
        else:
            broken.setattr(core.apply, step, fail)
        with pytest.raises((OSError, ApplyError), match="No space left"):
            apply(_target(), now=NOW + timedelta(hours=1), refresh=True)

    assert {p.name: p.read_bytes() for p in packet.iterdir()} == old
    assert (home / "applications.yaml").read_bytes() == record
    assert sorted(p.name for p in packet.parent.iterdir()) == ["draft", "packet"]


def test_a_record_nested_too_deeply_is_named(home: Path) -> None:
    (home / "applications.yaml").write_text("[" * 5000, encoding="utf-8")
    with pytest.raises(ApplyError, match="nested too deeply"):
        load_applications()


# --- times, when a clock was set back or a lock was waited for ---------------------------


def _ledger(home: Path) -> list[dict[str, str]]:
    return [json.loads(line) for line in (home / "ledger.log").read_text().splitlines()]


def test_a_clock_set_back_leaves_a_record_in_order(home: Path) -> None:
    """Mutation: use `now` as it came in `_apply`, `_void` or `record_outcome` -- fails."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    earlier = NOW - timedelta(seconds=5)
    apply(_target(), now=earlier, refresh=True)
    record_outcome("acme-ml", "withdrew", now=earlier)

    (application,) = load_applications()
    assert [s.at for s in application.sent] == [NOW, NOW]
    assert [o.occurred_at for o in application.outcomes] == [NOW]
    void_application("acme-ml", now=earlier)
    assert [e["at"] for e in _ledger(home)] == [NOW.isoformat()] * 3


def test_an_application_from_before_sends_were_kept_can_be_refreshed_early(home: Path) -> None:
    """Its first packet is unknown, so a refresh must not take the application's own time.
    Mutation: use that time -- the outcome recorded without a send makes it unreadable."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    body = yaml.safe_load((home / "applications.yaml").read_text())
    body[0]["sent"] = []
    body[0]["outcomes"] = [{"kind": "viewed", "occurred_at": NOW.isoformat()}]
    (home / "applications.yaml").write_text(yaml.safe_dump(body))
    apply(_target(), now=NOW - timedelta(days=1), refresh=True)
    assert load_applications()[0].sent[0].at > NOW


def test_a_change_that_would_make_the_record_unreadable_is_not_written(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutation: save it unread, or sign it first."""
    import core.apply

    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    before = _all_of(home)

    def as_given(_: object, now: datetime) -> datetime:
        return now

    monkeypatch.setattr(core.apply, "_after", as_given)
    with pytest.raises(ApplyError, match="cannot be read"):
        apply(_target(), now=NOW - timedelta(hours=1), refresh=True)
    assert _all_of(home) == before


def _out_of_order(home: Path) -> Path:
    """A record as an earlier version left it: three signed sends, the last one dated before
    the second. The interview was heard of after the second."""
    _built(home, "acme-ml")
    apply(_target(), now=NOW)
    path = home / "applications.yaml"
    body = yaml.safe_load(path.read_text())
    (first,) = body[0]["sent"]
    for minutes in (60, 30):
        at = (NOW + timedelta(minutes=minutes)).isoformat()
        body[0]["sent"].append({**first, "at": at})
        hashes = {k: v for k, v in first.items() if k.endswith("_sha256")}
        record_event({"event": "refresh", "job_id": "acme-ml", "at": at, **hashes})
    body[0]["outcomes"] = [{"kind": "interview", "occurred_at": at, "sent_index": 1}]
    path.write_text(yaml.safe_dump(body))
    return path


def test_a_record_with_only_its_times_out_of_order_opens_and_says_so(
    home: Path, capsys: pytest.CaptureFixture[str], recwarn: pytest.WarningsRecorder
) -> None:
    from core.cli import main

    path = _out_of_order(home)
    broken = path.read_bytes()
    assert main(["applications"]) == 0
    said = capsys.readouterr().err
    assert said.count("the times of the packets for 'acme-ml' were out of order") == 1
    assert path.read_bytes() == broken, "reading writes nothing"

    apply(_target(), now=NOW + timedelta(hours=2), refresh=True)
    recwarn.clear()
    (application,) = load_applications()
    assert not recwarn.list, "the next change saved it put right"
    hour = NOW + timedelta(hours=1)
    assert [s.at for s in application.sent] == [NOW, hour, hour, NOW + timedelta(hours=2)]
    assert [o.sent_index for o in application.outcomes] == [1]
    assert verify_ledger() == []


@pytest.mark.parametrize("sends", [1, 3])
def test_an_application_date_moved_by_hand_is_not_mended(home: Path, sends: int) -> None:
    """The ledger has the application itself at the first send's time, so that send isn't late.
    Mutation: move the sends to after whatever date stands there -- the record opens."""
    path = _out_of_order(home)
    body = yaml.safe_load(path.read_text())
    del body[0]["sent"][sends:]
    if sends == 1:
        body[0]["outcomes"] = []
    body[0]["submitted_at"] = (NOW + timedelta(hours=3)).isoformat()
    path.write_text(yaml.safe_dump(body))
    with pytest.raises(ApplyError, match="none before the application"):
        load_applications()


@pytest.mark.parametrize("wrong", ["hash", "time", "order", "outcome", "ledger", "unsigned"])
def test_a_record_with_anything_else_wrong_stays_refused(home: Path, wrong: str) -> None:
    """Mutation: mend whatever a new order makes valid -- a file changed by hand opens."""
    path = _out_of_order(home)
    body = yaml.safe_load(path.read_text())
    sent = body[0]["sent"]
    if wrong == "hash":
        sent[1]["resume_sha256"] = "f" * 64
    elif wrong == "time":
        sent[2]["at"] = (NOW + timedelta(minutes=20)).isoformat()
    elif wrong == "order":
        sent[0], sent[1] = sent[1], sent[0]
    elif wrong == "outcome":
        body[0]["outcomes"][0]["sent_index"] = 7
    elif wrong == "unsigned":
        (home / ".key").unlink()
    else:
        ledger = home / "ledger.log"
        ledger.chmod(0o600)
        ledger.write_text(ledger.read_text().replace("refresh", "Refresh"))
    path.write_text(yaml.safe_dump(body))
    with pytest.raises(ApplyError, match="not a readable application record"):
        load_applications()


# --- a refresh that was killed ------------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "new"),
    [
        ("core.apply._save = stop", False),
        ("Path.rename = lambda s, to: stop() if s.name.startswith('.st') else rename(s, to)", True),
        ("core.apply._clear_leftovers = stop", True),
    ],
)
def test_a_refresh_that_was_killed_leaves_a_packet_to_find(
    home: Path, step: str, new: bool
) -> None:
    """The packet put back is the one the record names. Mutation: put the old one back
    whatever was recorded, or leave what the killed process made."""
    from core.cli import main

    _built(home, "acme-ml")
    packet = apply(_target(), now=NOW)
    old = (packet / "resume.pdf").read_bytes()
    better = _rebuilt(home, "acme-ml")
    code = f"""
import os, core.apply
from datetime import UTC, datetime
from pathlib import Path
rename = Path.rename
def stop(*_): os._exit(9)
{step}
core.apply.apply(core.apply.Target.model_validate({_target().model_dump()!r}),
    now=datetime(2026, 10, 1, 16, tzinfo=UTC), refresh=True)
"""
    repo = Path(__file__).resolve().parents[1]
    killed = subprocess.run(
        [sys.executable, "-c", code], cwd=repo, env={**os.environ, "PYTHONPATH": str(repo)}
    )
    assert killed.returncode == 9
    assert len(list(packet.parent.iterdir())) > (2 if packet.exists() else 1), "premise"

    restore_packet("acme-ml")
    assert (packet / "resume.pdf").read_bytes() == (better if new else old)
    assert (
        load_applications()[0].resume_sha256 == hashlib.sha256(better if new else old).hexdigest()
    )
    if new:
        assert main(["interview", "acme-ml"]) == 0

    apply(_target(), now=NOW + timedelta(hours=2), refresh=True)
    left = {p.name for p in packet.parent.iterdir()} - {"interview"}
    assert left == {"draft", "packet"}
