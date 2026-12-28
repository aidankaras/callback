"""Two callback processes on one data folder: neither loses or undoes what the other saved."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

import core.buildcmd
import core.paths
from core.apply import Target, apply, load_applications
from core.buildcmd import build
from core.factscmd import confirm, retire, state
from core.finalize import verify_ledger
from core.paths import BusyError, ensure_home, job_lock, locked
from core.profile.models import Fact, FactKind, Provenance, Trust
from core.profile.store import StoreError, load_facts, save_facts
from core.resume.io import dump_doc
from tests.test_apply import _built as built  # pyright: ignore[reportPrivateUsage]
from tests.test_build import FACTS, sample_doc

ROUNDS = 20
REPO = Path(__file__).resolve().parents[1]

# How long a test waits for what always comes: for a lock its turn at which is a matter of luck,
# or for another process. A busy machine is many times slower, and only a hang takes this long.
PATIENCE = 600

# A terminal that answers yes to everything, for a process with nobody at the keyboard.
_PERSON = (
    f"import core.paths; core.paths._LOCK_WAIT = {PATIENCE}"
    """
import sys, time
from pathlib import Path
class Yes:
    def write(self, s): return len(s)
    def readline(self, size=-1): return "y\\n"
    def flush(self): pass
    def close(self): pass
print("ready", flush=True)
sys.stdin.readline()
"""
)


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    monkeypatch.setattr(core.paths, "_LOCK_WAIT", PATIENCE)
    return ensure_home()


def _fact(fid: str, *, confirmed: bool = False, **fields: object) -> Fact:
    provenance = (
        Provenance(source="user:typed", trust=Trust.USER_CONFIRMED)
        if confirmed
        else Provenance(source="import:resume.pdf", trust=Trust.IMPORT_UNCONFIRMED)
    )
    body = {"kind": FactKind.SKILL, "text": f"Skill {fid}", **fields}
    return Fact.model_validate({"id": fid, "provenance": provenance, **body})


def _start(code: str) -> subprocess.Popen[str]:
    """`code` in a process of its own, waiting for a line before it begins."""
    process = subprocess.Popen(
        [sys.executable, "-c", _PERSON + code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=REPO,
        env={**os.environ, "PYTHONPATH": str(REPO)},
    )
    assert process.stdout is not None
    assert process.stdout.readline() == "ready\n"
    return process


def _together(*codes: str) -> None:
    processes = [_start(code) for code in codes]
    for process in processes:
        assert process.stdin is not None
        process.stdin.write("go\n")
        process.stdin.flush()
    for process in processes:
        _, errors = process.communicate(timeout=PATIENCE)
        assert process.returncode == 0, errors


def test_what_a_person_decides_survives_a_session_that_adds_facts(tmp_path: Path) -> None:
    """Mutation: drop the lock from `add_from_file`, `confirm` or `retire` -- fails."""
    save_facts(
        {f"old{n}": _fact(f"old{n}", confirmed=True) for n in range(ROUNDS)}
        | {f"new{n}": _fact(f"new{n}") for n in range(ROUNDS)}
    )
    for n in range(ROUNDS):
        added = _fact(f"added{n}").model_dump(mode="json", by_alias=True)
        (tmp_path / f"{n}.yaml").write_text(yaml.safe_dump([added]), encoding="utf-8")

    _together(
        f"""
from core.factscmd import add_from_file
for n in range({ROUNDS}):
    added, refused = add_from_file(Path({str(tmp_path)!r}) / f"{{n}}.yaml")
    assert added == [f"added{{n}}"], refused
""",
        f"""
from core.factscmd import confirm, retire
for n in range({ROUNDS}):
    assert retire([f"old{{n}}"], open_tty=Yes) == [f"old{{n}}"]
    assert confirm([f"new{{n}}"], open_tty=Yes) == [f"new{{n}}"]
""",
    )

    stands = {fid: state(f) for fid, f in load_facts().items()}
    assert stands == (
        {f"old{n}": "retired" for n in range(ROUNDS)}
        | {f"new{n}": "confirmed" for n in range(ROUNDS)}
        | {f"added{n}": "unconfirmed" for n in range(ROUNDS)}
    )


def test_two_sessions_recording_applications_keep_every_one(home: Path) -> None:
    """Mutation: drop `record_lock` from `record_outcome` or `_append_ledger` -- fails."""
    body = [
        {
            "job_id": f"job-{n}",
            "company": "Acme",
            "title": "Engineer",
            "source": "other",
            "submitted_at": "2026-10-01T15:00:00+00:00",
            "resume_sha256": "0" * 64,
        }
        for n in range(2 * ROUNDS)
    ]
    (home / "applications.yaml").write_text(yaml.safe_dump(body), encoding="utf-8")
    code = """
from datetime import UTC, datetime
from core.apply import record_outcome
from core.finalize import record_event
now = datetime(2026, 10, 2, tzinfo=UTC)
for n in range({0}, {0} + {1}):
    record_outcome(f"job-{{n}}", "interview", now=now)
    record_event({{"event": "apply", "job_id": f"job-{{n}}", "at": now.isoformat()}})
"""
    _together(code.format(0, ROUNDS), code.format(ROUNDS, ROUNDS))

    assert [len(a.outcomes) for a in load_applications()] == [1] * (2 * ROUNDS)
    assert verify_ledger() == []
    assert len((home / "ledger.log").read_text().splitlines()) == 2 * ROUNDS


def test_a_process_that_was_killed_locks_nobody_out() -> None:
    save_facts({"a": _fact("a")})
    holder = _start(
        """
from core.paths import locked
with locked("facts", "your facts"):
    print("held", flush=True)
    time.sleep(3600)
"""
    )
    assert holder.stdin is not None and holder.stdout is not None
    try:
        holder.stdin.write("go\n")
        holder.stdin.flush()
        assert holder.stdout.readline() == "held\n"
        with (
            pytest.raises(BusyError, match="still changing your facts"),
            locked("facts", "your facts", wait=0),
        ):
            pytest.fail("the other process has it")
    finally:
        holder.kill()
        holder.communicate(timeout=PATIENCE)

    with locked("facts", "your facts", wait=30):
        save_facts({"b": _fact("b")})
    assert set(load_facts()) == {"b"}


class _Reading:
    """A person at the terminal while `meanwhile` happens in another window."""

    def __init__(self, meanwhile: Callable[[], object], answers: str = "y") -> None:
        self.meanwhile: Callable[[], object] | None = meanwhile
        self.answers = answers
        self.shown = ""

    def __call__(self) -> _Reading:
        return self

    def write(self, s: str, /) -> int:
        self.shown += s
        return len(s)

    def readline(self, size: int = -1, /) -> str:
        if self.meanwhile is not None:
            other = threading.Thread(target=self.meanwhile)
            self.meanwhile = None
            other.start()
            other.join(timeout=PATIENCE)
            assert not other.is_alive(), "the other window was kept waiting"
        return f"{self.answers}\n"

    def flush(self) -> None: ...
    def close(self) -> None: ...


def _put(*facts: Fact) -> None:
    save_facts(load_facts() | {f.id: f for f in facts})


def test_an_answer_counts_only_for_what_was_shown() -> None:
    """The store stays open to others while the person reads. Mutation: confirm by id."""
    save_facts({"a": _fact("a"), "b": _fact("b")})
    person = _Reading(lambda: _put(_fact("a", text="Skill a, and ten years of it")))

    assert confirm([], open_tty=person) == ["b"]

    assert state(load_facts()["a"]) == "unconfirmed"
    assert "  - Skill a\n      it reads differently now\nRun the same line again" in person.shown


def test_a_line_confirmed_under_a_job_meanwhile_is_shown_before_the_job_counts() -> None:
    """Mutation: compare only the fact asked about -- the job is confirmed with a line under
    it that this person's screen never held."""
    job = _fact("job", kind="experience", text="Clerk", organization="Tiny Shop")
    line = _fact("line", kind="experience_detail", text="Saved $40,000", parent="job")
    save_facts({"job": job, "line": line})

    person = _Reading(lambda: confirm(["line"], open_tty=_Reading(lambda: None)))
    assert confirm(["job"], open_tty=person) == []

    assert "  - Clerk\n      the entry it belongs to changed, or a line under it" in person.shown
    again = _Reading(lambda: None)
    assert confirm(["job"], open_tty=again) == ["job"]
    assert "Saved $40,000" in again.shown


def test_a_job_confirmed_meanwhile_does_not_cost_the_answer_about_its_line() -> None:
    """The job's words are the ones on the screen. Mutation: compare its trust as well."""
    job = _fact("job", kind="experience", text="Clerk", organization="Tiny Shop")
    line = _fact("line", kind="experience_detail", text="Saved $40,000", parent="job")
    save_facts({"job": job, "line": line})

    person = _Reading(lambda: confirm(["job"], open_tty=_Reading(lambda: None)))
    assert confirm(["line"], open_tty=person) == ["line"]
    assert {state(f) for f in load_facts().values()} == {"confirmed"}


@pytest.mark.parametrize(
    ("elsewhere", "answers", "said", "again"),
    [
        ("retire", "y", "it was taken out of use", False),
        ("decline", "y", "it was marked wrong", False),
        ("confirm", "n", "it was confirmed, and backs documents until", False),
        ("replace", "y", "it reads differently now", True),
    ],
)
def test_the_person_reads_what_happened_to_a_fact_they_answered_about(
    elsewhere: str, answers: str, said: str, again: bool
) -> None:
    """In the fact's words, never by an id the review does not show; and only what a review
    would offer again is promised again."""
    save_facts({"fact-17": _fact("fact-17", text="Kept the books")})
    done: dict[str, Callable[[], object]] = {
        "retire": lambda: retire(["fact-17"], open_tty=_Reading(lambda: None)),
        "decline": lambda: confirm([], open_tty=_Reading(lambda: None, "n")),
        "confirm": lambda: confirm([], open_tty=_Reading(lambda: None)),
        "replace": lambda: _put(_fact("fact-17", text="Kept two books")),
    }
    person = _Reading(done[elsewhere], answers)
    assert confirm([], open_tty=person) == []

    told = person.shown.partition("Not counted")[2]
    assert f"  - Kept the books\n      {said}" in told
    assert "fact-17" not in person.shown
    assert ("Run the same line again" in told) is again


def test_a_fact_confirmed_meanwhile_can_still_be_retired() -> None:
    save_facts({"a": _fact("a")})
    person = _Reading(lambda: confirm(["a"], open_tty=_Reading(lambda: None)))
    assert retire(["a"], open_tty=person) == ["a"]
    assert load_facts()["a"].was_confirmed()


def test_a_write_that_fails_adds_none_of_the_facts_in_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.factscmd import add_from_file

    save_facts({"a": _fact("a")})
    drafts = [_fact(f, text=f).model_dump(mode="json", by_alias=True) for f in ("b", "c")]
    source = tmp_path / "facts.yaml"
    source.write_text(yaml.safe_dump(drafts), encoding="utf-8")

    def full(*_: object) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as disk:
        disk.setattr("core.profile.store.write_private", full)
        with pytest.raises(StoreError, match="No space left"):
            add_from_file(source)
    assert set(load_facts()) == {"a"}
    assert add_from_file(source) == (["b", "c"], [])


def test_a_facts_file_in_use_for_a_moment_is_written_all_the_same(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows refuses to replace a file that a scanner has open. Mutation: call `replace`
    once -- fails there."""
    monkeypatch.setattr(core.paths, "_IN_USE_WAIT", PATIENCE)
    save_facts({"a": _fact("a")})
    handle = (home / "facts.yaml").open("rb")
    closing = threading.Timer(0.4, handle.close)
    closing.start()
    try:
        save_facts({"b": _fact("b")})
    finally:
        closing.join()
    assert set(load_facts()) == {"b"}


@pytest.mark.slow
def test_two_builds_of_one_job_take_turns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Mutation: drop `job_lock` from `build` -- the second ends inside the first."""
    save_facts(FACTS)
    first, second = tmp_path / "first.yaml", tmp_path / "second.yaml"
    first.write_text(dump_doc(sample_doc()), encoding="utf-8")
    second.write_text(dump_doc(sample_doc("Cut the queue to 300 items")), encoding="utf-8")
    real, inside, other_done = core.buildcmd.run_gates, threading.Event(), threading.Event()
    overlapped: list[bool] = []

    def slow_gates(*args: object, **kwargs: object) -> object:
        if not inside.is_set():
            inside.set()
            overlapped.append(other_done.wait(2.5))
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("core.buildcmd.run_gates", slow_gates)

    def build_second() -> None:
        inside.wait(PATIENCE)
        build(second, "northwind-de")
        other_done.set()

    other = threading.Thread(target=build_second)
    other.start()
    draft = build(first, "northwind-de").out_dir
    other.join(timeout=PATIENCE)

    assert overlapped == [False]
    assert other_done.is_set(), "the second build failed"
    assert (draft / "resume.yaml").read_bytes() == second.read_bytes()


def test_refreshes_that_waited_for_one_lock_are_recorded_in_order(home: Path) -> None:
    """Each took its time before it waited, and either may go first. Mutation: record the
    time as it was taken -- the record cannot be read again."""
    built(home, "acme-ml")
    target = Target(job_id="acme-ml", company="Acme", title="Engineer", source="other")
    start = datetime.now(tz=UTC)
    apply(target, now=start)
    rounds = 6
    for _ in range(rounds):
        with job_lock("acme-ml"):
            waiting = [
                threading.Thread(
                    target=apply,
                    args=(target,),
                    kwargs={"now": datetime.now(tz=UTC) + timedelta(seconds=n), "refresh": True},
                )
                for n in (0, 1)
            ]
            for refresh in waiting:
                refresh.start()
        for refresh in waiting:
            refresh.join(timeout=PATIENCE)
    (application,) = load_applications()
    assert len(application.sent) == 1 + 2 * rounds
    assert verify_ledger() == []
