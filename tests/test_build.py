from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from core.buildcmd import BuildError, build
from core.paths import ensure_home
from core.profile.models import Dates, Fact, FactKind, Identity, Provenance, Quantity, Trust
from core.profile.store import save_facts
from core.resume.io import dump_doc
from core.resume.models import Bullet, Entry, ResumeDoc, Section
from tests._platform import expected_mode, mode_of

CONFIRMED = Provenance(source="onboarding_answer", trust=Trust.USER_CONFIRMED)
FACTS = {
    "role": Fact(
        id="role",
        kind=FactKind.EXPERIENCE,
        text="Data Engineer at Northwind Analytics in Boston, MA",
        organization="Northwind Analytics",
        title="Data Engineer",
        location="Boston, MA",
        entities=["Northwind Analytics"],
        dates=Dates(start="2024-06", end="2025-08"),
        provenance=CONFIRMED,
    ),
    "queue": Fact(
        id="queue",
        kind=FactKind.EXPERIENCE_DETAIL,
        parent="role",
        text="Cut the review queue to 300 items using Python",
        numbers={"queue": Quantity(value=300)},
        entities=["Python"],
        provenance=CONFIRMED,
    ),
    **{
        fid: Fact(
            id=fid,
            kind=FactKind.EXPERIENCE_DETAIL,
            parent="role",
            text=text,
            entities=[entity],
            provenance=CONFIRMED,
        )
        for fid, text, entity in (
            ("loader", "Shipped the Airflow loader", "Airflow"),
            ("runbook", "Wrote the Terraform runbook", "Terraform"),
        )
    },
    "contact": Fact(
        id="contact",
        kind=FactKind.LINKS,
        text="Dana Vex, d@example.com",
        entities=["Dana Vex", "d@example.com"],
        provenance=CONFIRMED,
    ),
}


def sample_doc(bullet: str = "Cut the review queue to 300 items using Python") -> ResumeDoc:
    return ResumeDoc(
        identity=Identity(name="Dana Vex", email="d@example.com"),
        sections=[
            Section(
                title="Experience",
                entries=[
                    Entry(
                        heading="Northwind Analytics",
                        subheading="Data Engineer",
                        location="Boston, MA",
                        start="Jun 2024",
                        end="Aug 2025",
                        sources=["role"],
                        bullets=[
                            Bullet(text=bullet, sources=["queue"]),
                            Bullet(text="Shipped the Airflow loader", sources=["loader"]),
                            Bullet(text="Wrote the Terraform runbook", sources=["runbook"]),
                        ],
                    )
                ],
            ),
            Section(title="Skills", skills=["Python"]),
        ],
    )


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    save_facts(FACTS)
    return home


def _write(tmp_path: Path, doc: ResumeDoc) -> Path:
    path = tmp_path / "resume.yaml"
    path.write_text(dump_doc(doc), encoding="utf-8")
    return path


@pytest.mark.slow
def test_a_clean_build_passes_and_writes_private_artifacts(tmp_path: Path, home: Path) -> None:
    result = build(_write(tmp_path, sample_doc()), "northwind-de")
    assert result.report.verdict == "pass"
    assert result.exit_code == 0
    draft = home / "outputs" / "northwind-de" / "draft"
    assert result.out_dir == draft.resolve()
    for name in ("resume.pdf", "report.md", "report.json"):
        assert mode_of(draft / name) == expected_mode(draft / name, 0o600), name
    for directory in (draft, draft.parent):
        assert mode_of(directory) == expected_mode(directory, 0o700), directory
    assert not (home / "outputs" / "northwind-de" / "final").exists()


@pytest.mark.slow
def test_the_report_names_the_exact_pdf_and_document_it_judged(tmp_path: Path) -> None:
    source = _write(tmp_path, sample_doc())
    result = build(source, "northwind-de")
    record = json.loads((result.out_dir / "report.json").read_text())
    pdf = (result.out_dir / "resume.pdf").read_bytes()
    assert record["pdf_sha256"] == hashlib.sha256(pdf).hexdigest()
    assert record["doc_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert [o["gate"] for o in record["outcomes"]] == [
        "grounding",
        "claims",
        "roundtrip",
        "hidden",
        "skills",
        "lints",
        "style",
    ]


@pytest.mark.slow
def test_the_report_records_the_facts_it_graded_not_an_edit_made_during_the_build(
    tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fact edited while the build runs was not graded, so the report must not
    record the edited store: apply compares this hash to refuse a stale draft."""
    import core.buildcmd

    store = home / "facts.yaml"
    graded = store.read_bytes()
    real = core.buildcmd.run_gates

    def edit_then_grade(*args: object, **kwargs: object) -> object:
        store.write_bytes(graded + b"# edited mid-build\n")
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("core.buildcmd.run_gates", edit_then_grade)
    result = build(_write(tmp_path, sample_doc()), "northwind-de")
    record = json.loads((result.out_dir / "report.json").read_text())
    assert store.read_bytes() != graded  # premise: the store changed during the build
    assert record["facts_sha256"] == hashlib.sha256(graded).hexdigest()


@pytest.mark.slow
def test_a_failing_build_exits_2_and_leads_with_what_to_fix(tmp_path: Path) -> None:
    doc = _write(tmp_path, sample_doc("Cut the review queue to 999 items"))
    result = build(doc, "northwind-de")
    assert result.report.verdict == "fail"
    assert result.exit_code == 2
    report = (result.out_dir / "report.md").read_text()
    first_lines = report.splitlines()[:8]
    assert first_lines[0] == "# FAIL"
    assert any("999" in line for line in first_lines), first_lines


def _first_page_text(pdf: Path) -> str:
    import pdfplumber

    with pdfplumber.open(pdf) as opened:
        return opened.pages[0].extract_text() or ""


@pytest.mark.slow
@pytest.mark.parametrize(("bullet", "stamped"), [("to 999 items", True), ("to 300 items", False)])
def test_only_a_failed_draft_is_stamped(tmp_path: Path, bullet: str, stamped: bool) -> None:
    """A failed draft is still delivered but must not pass for a finished one;
    the report's hash names the stamped bytes actually delivered. Mutation:
    stamp nothing -- the failed draft reads like a passing one."""
    doc = _write(tmp_path, sample_doc(f"Cut the review queue {bullet} using Python"))
    result = build(doc, "northwind-de")
    assert (result.report.verdict == "fail") is stamped  # premise
    pdf = result.out_dir / "resume.pdf"
    assert _first_page_text(pdf).startswith("DRAFT: did not pass its gates") is stamped
    record = json.loads((result.out_dir / "report.json").read_text())
    assert record["pdf_sha256"] == hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert [p.name for p in result.out_dir.iterdir() if "stamp" in p.name] == []


@pytest.mark.parametrize("job", ["", "../escape", "Upper", "a/b", "-lead", "x" * 65])
def test_an_unsafe_job_id_is_refused_before_anything_is_written(
    tmp_path: Path, home: Path, job: str
) -> None:
    with pytest.raises(BuildError, match="job id"):
        build(_write(tmp_path, sample_doc()), job)
    assert list((home / "outputs").iterdir()) == []


@pytest.mark.slow
def test_the_cli_exit_code_is_the_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from core.cli import main

    assert main(["build", str(_write(tmp_path, sample_doc())), "--job", "ok"]) == 0
    bad = tmp_path / "bad.yaml"
    bad.write_text(dump_doc(sample_doc("Cut the review queue to 999 items")), encoding="utf-8")
    assert main(["build", str(bad), "--job", "bad"]) == 2
    assert main(["build", str(tmp_path / "missing.yaml"), "--job", "x"]) == 3
    assert "NOTHING FLAGGED" in capsys.readouterr().out


@pytest.mark.slow
def test_a_planted_symlink_at_the_pdf_path_is_replaced_not_followed(
    tmp_path: Path, home: Path
) -> None:
    victim = tmp_path / "outside.txt"
    victim.write_text("SECRET", encoding="utf-8")
    victim.chmod(0o644)
    draft = home / "outputs" / "sym" / "draft"
    draft.mkdir(parents=True)
    (draft / "resume.pdf").symlink_to(victim)

    build(_write(tmp_path, sample_doc()), "sym")
    assert victim.read_text(encoding="utf-8") == "SECRET"
    assert mode_of(victim) == expected_mode(victim, 0o644)
    assert not (draft / "resume.pdf").is_symlink()


@pytest.mark.slow
def test_a_render_failure_leaves_no_stale_report_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core.render.typst import RenderError

    source = _write(tmp_path, sample_doc())
    first = build(source, "stale")
    assert (first.out_dir / "report.md").read_text().startswith("# NOTHING FLAGGED")

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RenderError("requested font is not embedded")

    monkeypatch.setattr("core.buildcmd.render", broken)
    with pytest.raises(BuildError, match="not embedded"):
        build(source, "stale")
    # The document itself is not cleared: the skill writes it here, so it may be
    # the only copy. Nothing that could be read as a judgement is left.
    assert sorted(p.name for p in first.out_dir.iterdir()) == ["resume.yaml"]


def test_a_job_id_with_a_trailing_newline_is_refused(tmp_path: Path, home: Path) -> None:
    with pytest.raises(BuildError, match="job id"):
        build(_write(tmp_path, sample_doc()), "nl\n")
    assert list((home / "outputs").iterdir()) == []


@pytest.mark.slow
def test_the_draft_holds_the_document_it_was_built_from(tmp_path: Path) -> None:
    """`apply` and `interview` read resume.yaml from the draft, so a build from
    a file anywhere else must leave it there. Mutation: do not copy it -- the
    draft has no resume.yaml and applying reports it as changed."""
    source = tmp_path / "elsewhere" / "resume.yaml"
    source.parent.mkdir()
    source.write_text(dump_doc(sample_doc()), encoding="utf-8")
    result = build(source, "acme")
    staged = result.out_dir / "resume.yaml"
    assert staged.read_bytes() == source.read_bytes()
    assert mode_of(staged) == expected_mode(staged, 0o600)
    report = json.loads((result.out_dir / "report.json").read_text())
    assert hashlib.sha256(staged.read_bytes()).hexdigest() == report["doc_sha256"]


def _long_doc() -> ResumeDoc:
    doc = sample_doc()
    entry = doc.sections[0].entries[0]
    bullets = [Bullet(text="Shipped the loader", sources=["loader"])] * 6
    entries = [entry.model_copy(update={"bullets": bullets}) for _ in range(8)]
    return doc.model_copy(
        update={"sections": [doc.sections[0].model_copy(update={"entries": entries})]}
    )


@pytest.mark.parametrize(("allowed", "flagged"), [(None, True), (2, False)])
@pytest.mark.slow
def test_a_build_holds_the_resume_to_the_candidates_own_page_limit(
    tmp_path: Path, home: Path, allowed: int | None, flagged: bool
) -> None:
    from core.render.geometry import page_fill
    from core.triage import Profile, save_profile

    if allowed is not None:
        save_profile(Profile(resume_pages=allowed))

    result = build(_write(tmp_path, _long_doc()), "northwind-de")

    draft = home / "outputs" / "northwind-de" / "draft"
    assert len(page_fill(draft / "resume.pdf")) == 2
    lints = next(o for o in result.report.outcomes if o.gate == "lints")
    assert any(f.startswith("page_count") for f in lints.findings) is flagged


@pytest.mark.slow
def test_a_document_naming_a_missing_brief_cannot_build(tmp_path: Path, home: Path) -> None:
    doc = sample_doc().model_copy(update={"brief": "absent"})
    with pytest.raises(BuildError, match="no brief named 'absent'"):
        build(_write(tmp_path, doc), "northwind-de")


@pytest.mark.slow
def test_a_report_written_before_the_style_gate_still_reads(tmp_path: Path, home: Path) -> None:
    """A stored report is read as JSON by field, never rebuilt into a
    `GateReport`, so one with fewer gates than `GATES` stays usable."""
    from core.recurring import recurring
    from core.templates import save

    build(_write(tmp_path, sample_doc()), "northwind-de")
    path = home / "outputs" / "northwind-de" / "draft" / "report.json"
    record = json.loads(path.read_text())
    record["outcomes"] = [o for o in record["outcomes"] if o["gate"] != "style"]
    path.write_text(json.dumps(record))
    assert [o["gate"] for o in record["outcomes"]][-1] == "lints"  # premise: pre-style shape
    assert save("northwind-de", "base").is_file()
    assert recurring().unreadable == ()


@pytest.mark.slow
def test_a_build_checks_against_the_brief_it_names(tmp_path: Path, home: Path) -> None:
    """Mutation: drop `brief=brief` where the build calls `run_gates` -- the
    style gate then fails as naming a brief not loaded, not as copying."""
    from tests.test_briefs import store_brief

    store_brief(home, "data-eng", "Ran a dependable nightly batch scheduler for the finance team")
    bullet = (
        "Cut the review queue to 300 items with a dependable nightly batch scheduler for Python"
    )
    # Premise: the shared run is not the cited fact's own wording.
    assert "dependable" not in FACTS["queue"].text
    doc = sample_doc(bullet).model_copy(update={"brief": "data-eng"})
    result = build(_write(tmp_path, doc), "northwind-de")
    style = next(o for o in result.report.outcomes if o.gate == "style")
    assert style.findings == (
        "entry 1 (Northwind Analytics), bullet 1: copies an exemplar of the data-eng brief: "
        "'a dependable nightly batch scheduler for'",
    )


@pytest.mark.slow
def test_a_build_refuses_a_brief_that_fails_its_check_and_clears_the_old_draft(
    tmp_path: Path, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from core.cli import main
    from tests.test_briefs import SOURCE, store_brief

    build(_write(tmp_path, sample_doc()), "northwind-de")
    draft = home / "outputs" / "northwind-de" / "draft"
    assert (draft / "report.json").is_file()  # premise: a previous build's draft is there
    store_brief(home, "data-eng", sources=[{**SOURCE, "url": "https://www.linkedin.com/x"}])
    doc = sample_doc().model_copy(update={"brief": "data-eng"})
    assert main(["build", str(_write(tmp_path, doc)), "--job", "northwind-de"]) == 3
    assert "source 's1' is on linkedin.com" in capsys.readouterr().err
    assert not (draft / "report.json").exists()
    assert not (draft / "resume.pdf").exists()


@pytest.mark.slow
def test_a_document_saved_with_windows_line_endings_builds_and_seals(tmp_path: Path) -> None:
    r"""Gated hashes are of bytes, never of text, so line endings are part of
    them. A document saved with CRLF, as a Windows editor writes it, must
    build, and the seal must accept the very bytes the build judged; a newline
    translated afterwards is a change, and is refused. (`Path.write_text` translates
    them on Windows, so the fixture writes bytes.) Mutation: hash or copy the document as text in
    `build` -- the seal refuses the draft it was given."""
    from datetime import UTC, datetime

    from core.finalize import FinalizeError, finalize

    source = tmp_path / "resume.yaml"
    source.write_bytes(dump_doc(sample_doc()).replace("\n", "\r\n").encode())
    result = build(source, "crlf")
    assert result.report.verdict == "pass"
    staged = result.out_dir / "resume.yaml"
    assert staged.read_bytes() == source.read_bytes()
    assert b"\r\n" in staged.read_bytes()
    finalize("crlf", now=datetime(2026, 10, 1, tzinfo=UTC))

    build(source, "translated")
    draft = tmp_path / "cb" / "outputs" / "translated" / "draft" / "resume.yaml"
    draft.write_bytes(draft.read_bytes().replace(b"\r\n", b"\n"))
    with pytest.raises(FinalizeError, match="changed since it was gated"):
        finalize("translated", now=datetime(2026, 10, 1, tzinfo=UTC))


@pytest.mark.slow
def test_a_resume_is_copied_from_a_data_folder_that_cannot_be_locked(
    tmp_path: Path, home: Path
) -> None:
    """Copying writes nothing there, so a folder it may only read is enough. A file where the
    locks would stand is how every system refuses to make one. A build is still refused."""
    from core.copyout import copy_out
    from core.paths import DataHomeError, delete_all

    source = _write(tmp_path, sample_doc())
    build(source, "northwind-de")
    for lock in (home / ".locks").iterdir():
        lock.unlink()
    (home / ".locks").rmdir()
    (home / ".locks").write_text("")

    assert copy_out("northwind-de", tmp_path).pdf.is_file()
    with pytest.raises(DataHomeError, match="cannot write to its data folder"):
        build(source, "northwind-de")
    list(delete_all())
    assert list(home.iterdir()) == []


# --- a number however it is written, and a name in any script (evals/number-forms) --------

_FORMS = yaml.safe_load(
    (Path(__file__).resolve().parent.parent / "evals" / "number-forms" / "forms.yaml").read_text(
        encoding="utf-8"
    )
)
PLACES = [row for row in _FORMS if row.get("places")]
NAMED = ["Built reports with Élan", "Built reports with Яндекс"]


def _forms_doc() -> ResumeDoc:
    """Every form of `PLACES` and two names as bullets, each citing a fact of its own."""
    doc = sample_doc()
    lines = [row["line"] for row in PLACES] + NAMED
    doc.sections[0].entries[0].bullets = [
        Bullet(text=line, sources=[f"form{i}"]) for i, line in enumerate(lines)
    ]
    return doc


def _form_facts(*, backed: bool) -> dict[str, Fact]:
    """A fact for each bullet of `_forms_doc`: with the figure or the name, or with neither."""
    facts = dict(FACTS)
    for i, row in enumerate(PLACES):
        numbers = {
            f"n{j}": Quantity.model_validate(b if isinstance(b, dict) else {"value": b})
            for j, b in enumerate(row["backs"])
        }
        facts[f"form{i}"] = Fact(
            id=f"form{i}",
            kind=FactKind.EXPERIENCE_DETAIL,
            parent="role",
            text="Did the work",
            numbers=numbers if backed else {},
            provenance=CONFIRMED,
        )
    for i, line in enumerate(NAMED, start=len(PLACES)):
        facts[f"form{i}"] = Fact(
            id=f"form{i}",
            kind=FactKind.EXPERIENCE_DETAIL,
            parent="role",
            text=line if backed else "Built reports",
            provenance=CONFIRMED,
        )
    return facts


@pytest.mark.slow
def test_a_build_and_the_receipts_page_hold_every_form_and_name_to_the_facts(
    tmp_path: Path,
) -> None:
    """The final review's finding: "Ran a twenty-person team with a .5M budget and grew usage
    x40 at Élan" built, and the receipts page called such a line backed."""
    from core.receipts import view

    assert len(PLACES) >= 10
    count = len(PLACES) + len(NAMED)
    save_facts(_form_facts(backed=False))
    result = build(_write(tmp_path, _forms_doc()), "forms")
    assert result.report.verdict == "fail" and result.exit_code == 2
    refused = next(o.findings for o in result.report.outcomes if o.gate == "grounding")
    for i, row in enumerate(PLACES, start=1):
        mine = [f for f in refused if f"bullet {i}:" in f]
        assert mine and all("unresolved_number" in f for f in mine), (row["line"], refused)
    for i, line in enumerate(NAMED, start=len(PLACES) + 1):
        mine = [f for f in refused if f"bullet {i}:" in f]
        assert len(mine) == 1 and "unsupported_name" in mine[0], (line, refused)
    page = view.page_data(view.load("forms"))
    assert [line["state"] for line in page["lines"][:count]] == ["refused"] * count

    save_facts(_form_facts(backed=True))
    result = build(_write(tmp_path, _forms_doc()), "forms")
    # A warning is left: thirteen bullets under one role. Nothing is refused.
    assert result.report.verdict != "fail", [o.findings for o in result.report.outcomes]
    assert next(o for o in result.report.outcomes if o.gate == "grounding").findings == ()
    built = view.load("forms")
    assert "refused" not in [line["state"] for line in view.page_data(built)["lines"]]
    # A line reworded on the page is judged by the same check: the review's own example
    # was called backed.
    for wording in (
        "Ran a thirty-five-person team",
        "Grew usage x41",
        "Managed a .6M budget",
        "Cut costs by two-thirds",
        "Moved two trillion rows",
    ):
        assert view.check(built, 0, wording)["line"]["state"] == "refused", wording
    again = view.check(built, len(PLACES), "Built reports with Élan and Škoda")
    assert again["line"]["state"] == "refused"
