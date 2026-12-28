from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from core.finalize import FinalizeError, finalize, record_event, verify, verify_ledger
from core.paths import ensure_home
from tests._platform import expected_mode, mode_of

NOW = datetime(2026, 10, 1, 15, 0, tzinfo=UTC)
RESUME = "identity: {name: Dana Vex, email: d@example.com}\nsections: []\n"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    (home / "facts.yaml").write_bytes(b"{}\n")  # exact bytes: the seal hashes these
    return home


def _built(home: Path, job: str, verdict: str = "pass") -> Path:
    draft = home / "outputs" / job / "draft"
    draft.mkdir(parents=True)
    pdf = b"%PDF-1.7 gated " + job.encode()
    (draft / "resume.pdf").write_bytes(pdf)
    (draft / "resume.yaml").write_bytes(RESUME.encode())  # exact bytes: the hash is of these
    report: dict[str, object] = {
        "verdict": verdict,
        "pdf_sha256": hashlib.sha256(pdf).hexdigest(),
        "doc_sha256": hashlib.sha256(RESUME.encode()).hexdigest(),
        "outcomes": [{"gate": "grounding", "verdict": verdict, "findings": []}],
        "facts_sha256": hashlib.sha256((home / "facts.yaml").read_bytes()).hexdigest(),
    }
    (draft / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return draft


def test_a_passing_draft_is_sealed_read_only_with_a_signed_manifest(home: Path) -> None:
    _built(home, "acme")
    final = finalize("acme", now=NOW)
    assert sorted(p.name for p in final.iterdir()) == [
        "manifest.json",
        "report.json",
        "resume.pdf",
        "resume.yaml",
    ]
    for p in final.iterdir():
        assert mode_of(p) == expected_mode(p, 0o444), p.name
    manifest = json.loads((final / "manifest.json").read_text())
    assert (
        manifest["files"]["resume.pdf"]
        == hashlib.sha256((final / "resume.pdf").read_bytes()).hexdigest()
    )
    assert manifest["facts_sha256"] == hashlib.sha256(b"{}\n").hexdigest()
    assert mode_of(home / ".key") == expected_mode(home / ".key", 0o600)
    assert verify("acme") == []


def test_a_draft_that_did_not_pass_is_not_sealed(home: Path) -> None:
    _built(home, "acme", verdict="fail")
    with pytest.raises(FinalizeError, match="did not pass"):
        finalize("acme", now=NOW)
    assert not (home / "outputs" / "acme" / "final").exists()


def test_a_sealed_document_is_never_resealed(home: Path) -> None:
    _built(home, "acme")
    finalize("acme", now=NOW)
    with pytest.raises(FinalizeError, match="already sealed"):
        finalize("acme", now=NOW)


def test_tampering_with_a_sealed_file_is_detected(home: Path) -> None:
    """Mutation: skip the file hashes in verify -- this test fails."""
    _built(home, "acme")
    final = finalize("acme", now=NOW)
    pdf = final / "resume.pdf"
    pdf.chmod(0o644)
    pdf.write_bytes(b"%PDF edited")
    assert verify("acme") == ["resume.pdf does not match its sealed hash"]


def test_a_rewritten_manifest_fails_its_signature(home: Path) -> None:
    """Re-hashing a tampered file into the manifest is caught by the HMAC.
    Mutation: skip the signature check -- this test fails."""
    _built(home, "acme")
    final = finalize("acme", now=NOW)
    for name in ("resume.pdf", "manifest.json"):
        (final / name).chmod(0o644)
    (final / "resume.pdf").write_bytes(b"%PDF edited")
    manifest = json.loads((final / "manifest.json").read_text())
    manifest["files"]["resume.pdf"] = hashlib.sha256(b"%PDF edited").hexdigest()
    (final / "manifest.json").write_text(json.dumps(manifest))
    assert verify("acme") == ["the manifest's signature does not match; it was altered"]


def test_the_ledger_chains_every_seal_and_detects_a_rewritten_entry(home: Path) -> None:
    for job in ("a", "b", "c"):
        _built(home, job)
        finalize(job, now=NOW)
    assert verify_ledger() == []
    ledger = home / "ledger.log"
    lines = ledger.read_text().splitlines()
    assert len(lines) == 3
    entry = json.loads(lines[1])
    entry["job_id"] = "forged"
    lines[1] = json.dumps(entry, sort_keys=True)
    ledger.chmod(0o644)
    ledger.write_text("\n".join(lines) + "\n")
    problems = verify_ledger()
    assert problems and "entry 1" in problems[0], problems


def test_deleting_a_ledger_entry_breaks_the_chain(home: Path) -> None:
    """Mutation: chain each entry to nothing -- a removed middle entry passes."""
    for job in ("a", "b", "c"):
        _built(home, job)
        finalize(job, now=NOW)
    ledger = home / "ledger.log"
    lines = ledger.read_text().splitlines()
    ledger.chmod(0o644)
    ledger.write_text(lines[0] + "\n" + lines[2] + "\n")
    # The chain message itself, first: a looser `!= []` also passes on the
    # missing seal and the head count, which hold without the chain check.
    problems = verify_ledger()
    assert problems == [
        "entry 1 does not follow the entry before it: an entry was removed or reordered"
    ]


@pytest.mark.parametrize("damage", ["cut", "no-head", "forged-head"])
def test_entries_removed_from_the_end_of_the_ledger_are_reported(home: Path, damage: str) -> None:
    """The removed entry is an application, which no sealed document needs, so
    the chain and the seal cross-check both still hold. Mutation: skip the
    head check -- every case reads as intact."""
    _built(home, "a")
    finalize("a", now=NOW)
    record_event({"event": "apply", "job_id": "a", "at": NOW.isoformat()})
    assert verify_ledger() == []  # premise
    ledger = home / "ledger.log"
    head = home / "ledger.head"
    ledger.chmod(0o644)
    ledger.write_text(ledger.read_text().splitlines()[0] + "\n")
    if damage == "no-head":
        head.chmod(0o644)
        head.unlink()
    elif damage == "forged-head":
        head.chmod(0o644)
        body = json.loads(head.read_text())
        body["count"] = 1
        head.write_text(json.dumps(body))
    expected = {
        "cut": "entries were removed from its end",
        "no-head": "has no head record",
        "forged-head": "not written with this data home's key",
    }[damage]
    problems = verify_ledger()
    assert problems and expected in problems[-1], (damage, problems)


def _cut_last_entry(home: Path) -> None:
    ledger = home / "ledger.log"
    ledger.chmod(0o644)
    ledger.write_text("\n".join(ledger.read_text().splitlines()[:-1]) + "\n")


def test_a_write_after_the_ledger_was_cut_short_is_refused(home: Path) -> None:
    """Appending rebuilds the head, which on a shortened file would erase the evidence of
    the cut. Mutation: skip the
    check before appending -- the second `record_event` succeeds and
    `verify_ledger` reads as intact."""
    _built(home, "a")
    finalize("a", now=NOW)
    record_event({"event": "apply", "job_id": "a", "at": NOW.isoformat()})
    _cut_last_entry(home)
    assert "entries were removed from its end" in verify_ledger()[-1]  # premise
    with pytest.raises(FinalizeError, match="removed from its end"):
        record_event({"event": "apply", "job_id": "b", "at": NOW.isoformat()})
    assert "entries were removed from its end" in verify_ledger()[-1]


@pytest.mark.parametrize("damage", ["emptied", "deleted"])
def test_a_write_after_the_whole_ledger_was_removed_is_refused(home: Path, damage: str) -> None:
    """The head still records the entries. Mutation: treat a missing or empty
    ledger as new whatever the head says -- the write succeeds and
    `verify_ledger` reads as intact."""
    for job in ("a", "b", "c"):
        record_event({"event": "apply", "job_id": job, "at": NOW.isoformat()})
    ledger = home / "ledger.log"
    ledger.chmod(0o644)
    if damage == "emptied":
        ledger.write_text("")
    else:
        ledger.unlink()
    assert "entries were removed from its end" in verify_ledger()[-1]  # premise
    with pytest.raises(FinalizeError, match="does not verify"):
        record_event({"event": "apply", "job_id": "d", "at": NOW.isoformat()})
    assert "entries were removed from its end" in verify_ledger()[-1]


def test_a_seal_onto_a_broken_ledger_writes_nothing(home: Path) -> None:
    """Refused before `final/` is created, so no sealed document exists without
    its ledger entry."""
    _built(home, "a")
    finalize("a", now=NOW)
    record_event({"event": "apply", "job_id": "a", "at": NOW.isoformat()})
    _cut_last_entry(home)
    _built(home, "b")
    with pytest.raises(FinalizeError, match="removed from its end"):
        finalize("b", now=NOW)
    assert not (home / "outputs" / "b" / "final").exists()


def test_a_ledger_from_before_the_head_record_still_accepts_writes(home: Path) -> None:
    """A data home whose ledger predates `ledger.head` gets one on its next
    write, as `_head_problems` tells the candidate it will."""
    _built(home, "a")
    finalize("a", now=NOW)
    head = home / "ledger.head"
    head.chmod(0o644)
    head.unlink()
    record_event({"event": "apply", "job_id": "a", "at": NOW.isoformat()})
    assert verify_ledger() == []


# --- the ledger must be anchored, not merely self-consistent ----------------------------


@pytest.mark.parametrize("damage", ["delete", "empty", "truncate", "replace", "garbage"])
def test_a_damaged_ledger_is_reported_while_sealed_documents_exist(home: Path, damage: str) -> None:
    """Mutations: drop the per-entry HMAC, or treat a missing ledger as intact
    -- the replace and delete cases pass."""
    for job in ("a1", "a2", "a3"):
        _built(home, job)
        finalize(job, now=NOW)
    ledger = home / "ledger.log"
    lines = ledger.read_text().splitlines()
    ledger.chmod(0o644)
    if damage == "delete":
        ledger.unlink()
    elif damage == "empty":
        ledger.write_text("")
    elif damage == "truncate":
        ledger.write_text(lines[0] + "\n")
    elif damage == "garbage":
        ledger.write_text("5\n")
    else:
        # A fresh chain written without the key: every entry is self-consistent.
        import hashlib as h

        previous = "0" * 64
        out: list[str] = []
        # It names the real sealed jobs, so only the keyed MAC can tell it apart.
        for job in ("a1", "a2", "a3"):
            entry: dict[str, object] = {
                "event": "finalize",
                "job_id": job,
                "previous_sha256": previous,
            }
            entry["entry_sha256"] = h.sha256(json.dumps(entry, sort_keys=True).encode()).hexdigest()
            previous = str(entry["entry_sha256"])
            out.append(json.dumps(entry, sort_keys=True))
        ledger.write_text("\n".join(out) + "\n")
    expected = {
        "delete": "missing or empty",
        "empty": "missing or empty",
        "truncate": "has no ledger entry",
        "garbage": "not readable",
        "replace": "not written with this data home's key",
    }[damage]
    problems = verify_ledger()
    assert problems and expected in problems[0], (damage, problems)


def test_verify_requires_the_seal_to_be_in_the_ledger(home: Path) -> None:
    _built(home, "a1")
    finalize("a1", now=NOW)
    (home / "ledger.log").chmod(0o644)
    (home / "ledger.log").unlink()
    assert verify("a1") != []


def test_a_file_added_to_a_sealed_document_is_reported(home: Path) -> None:
    _built(home, "a1")
    final = finalize("a1", now=NOW)
    final.chmod(0o755)
    (final / "cover-letter.pdf").write_bytes(b"%PDF slipped in")
    assert verify("a1") == ["cover-letter.pdf is in final/ but was not sealed"]


def test_verify_never_creates_a_key(home: Path) -> None:
    """Mutation: let verify generate the key -- the old one is lost and every
    seal reads as altered."""
    _built(home, "a1")
    finalize("a1", now=NOW)
    (home / ".key").unlink()
    assert verify("a1") == ["the signing key is missing; nothing can be verified"]
    assert not (home / ".key").exists()


def test_the_seal_records_the_facts_the_gates_judged_not_the_facts_now(home: Path) -> None:
    draft = _built(home, "a1")
    report = json.loads((draft / "report.json").read_text())
    report["facts_sha256"] = hashlib.sha256(b"{}\n").hexdigest()
    (draft / "report.json").write_text(json.dumps(report))
    (home / "facts.yaml").write_text("changed: {}\n")
    with pytest.raises(FinalizeError, match="facts have changed"):
        finalize("a1", now=NOW)


# --- a write that fails halfway -----------------------------------------------------------


def _full_at(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the disk full for the one file called `name`."""
    import core.finalize

    real = core.finalize.write_private

    def write(path: Path, text: str) -> None:
        if path.name == name:
            raise OSError(28, "No space left on device", str(path))
        real(path, text)

    monkeypatch.setattr(core.finalize, "write_private", write)


def _event(job: str) -> dict[str, object]:
    return {"event": "apply", "job_id": job, "at": NOW.isoformat()}


def test_a_head_that_could_not_be_written_does_not_lock_the_record(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ledger holds one entry the head does not, as a failed write of the head leaves it.
    It may fail again before it works. Mutation: write the head only after the new entry --
    c is recorded, two past the head, and everything is refused for good."""
    record_event(_event("a"))
    head = home / "ledger.head"
    old = head.read_bytes()
    record_event(_event("b"))
    head.chmod(0o600)
    head.write_bytes(old)
    assert verify_ledger() == []

    with monkeypatch.context() as disk:
        _full_at("ledger.head", disk)
        with pytest.raises(OSError, match="No space left"):
            record_event(_event("c"))
    assert verify_ledger() == []
    record_event(_event("d"))

    assert verify_ledger() == []
    entries = [json.loads(line) for line in (home / "ledger.log").read_text().splitlines()]
    assert [e["job_id"] for e in entries] == ["a", "b", "d"]
    assert json.loads(head.read_text())["count"] == 3


def test_a_ledger_two_entries_past_its_head_is_refused(home: Path) -> None:
    """Mutation: accept any longer ledger."""
    record_event(_event("a"))
    head = home / "ledger.head"
    old = head.read_bytes()
    record_event(_event("b"))
    record_event(_event("c"))
    head.chmod(0o600)
    head.write_bytes(old)
    with pytest.raises(FinalizeError, match="does not verify"):
        record_event(_event("d"))


def test_an_extra_entry_does_not_hide_a_changed_history(home: Path) -> None:
    """One entry more than the head counts, but not after the entry the head names.
    Mutation: compare only the counts."""
    record_event(_event("a"))
    head, ledger = home / "ledger.head", home / "ledger.log"
    old = head.read_bytes()
    for path in (head, ledger):
        path.chmod(0o600)
        path.unlink()
    record_event(_event("x"))
    record_event(_event("y"))
    head.chmod(0o600)
    head.write_bytes(old)
    assert verify_ledger() != []
    with pytest.raises(FinalizeError, match="does not verify"):
        record_event(_event("z"))


@pytest.mark.parametrize("name", ["manifest.json", "ledger.log", "ledger.head"])
def test_a_seal_that_failed_can_be_made_again(
    home: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Mutation: write into `final/` itself -- the retry says "already sealed"."""
    _built(home, "acme")
    job = home / "outputs" / "acme"
    with monkeypatch.context() as disk:
        _full_at(name, disk)
        with pytest.raises(OSError, match="No space left"):
            finalize("acme", now=NOW)
    assert [p.name for p in job.iterdir()] == ["draft"]

    finalize("acme", now=NOW)
    assert verify("acme") == [] and verify_ledger() == []


def test_half_a_seal_left_by_an_earlier_version_is_replaced(home: Path) -> None:
    """Mutation: refuse whenever `final/` exists. A sealed one that lost its manifest is
    still refused: the ledger names it."""
    _built(home, "acme")
    half = home / "outputs" / "acme" / "final"
    half.mkdir()
    (half / "resume.pdf").write_bytes(b"%PDF-1.7 gated acme")
    finalize("acme", now=NOW)
    assert verify("acme") == []

    (half / "manifest.json").chmod(0o600)
    (half / "manifest.json").unlink()
    with pytest.raises(FinalizeError, match="already sealed"):
        finalize("acme", now=NOW)


def test_a_seal_is_never_dated_before_what_the_ledger_says_of_its_job(home: Path) -> None:
    """Mutation: seal with the time as it came. Another job's times are its own."""
    later = NOW.replace(hour=20)
    record_event({**_event("acme"), "at": later.isoformat()})
    for job, at in (("acme", later), ("globex", NOW)):
        _built(home, job)
        manifest = json.loads((finalize(job, now=NOW) / "manifest.json").read_text())
        assert manifest["sealed_at"] == at.isoformat()
    entries = [json.loads(line) for line in (home / "ledger.log").read_text().splitlines()]
    assert [e["at"] for e in entries] == [later.isoformat(), later.isoformat(), NOW.isoformat()]


def test_what_a_killed_seal_left_is_cleared_and_a_packets_is_not(home: Path) -> None:
    job = _built(home, "acme").parent
    for name, file in ((".staging.seal", "manifest.json"), (".staging.packet", "resume.pdf")):
        (job / name).mkdir()
        (job / name / file).write_text("{}")
        (job / name / file).chmod(0o444)
    finalize("acme", now=NOW)
    assert {p.name for p in job.iterdir()} == {"draft", "final", ".staging.packet"}
