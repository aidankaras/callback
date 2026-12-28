from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from core.paths import ensure_home
from core.templates import TemplateError, listing, save, use
from tests._platform import WINDOWS, expected_mode, mode_of

DOC = "identity: {name: Dana Vex, email: d@example.com}\nsections: []\n"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    return ensure_home()


def _draft(home: Path, job: str, verdict: str = "pass", doc: str = DOC) -> Path:
    """A draft as `callback build` leaves it: the document, and a report whose
    hash names the bytes it judged."""
    draft = home / "outputs" / job / "draft"
    draft.mkdir(parents=True)
    (draft / "resume.yaml").write_bytes(doc.encode())  # exact bytes: the hash is of these
    (draft / "resume.pdf").write_bytes(b"%PDF gated")
    report = {"verdict": verdict, "doc_sha256": hashlib.sha256(doc.encode()).hexdigest()}
    (draft / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return draft


def test_a_gated_draft_is_saved_and_reused_as_a_draft(home: Path) -> None:
    saved = save("acme-ml", "ml-intern") if _draft(home, "acme-ml") else None
    assert saved is not None
    assert [t.name for t in listing()] == ["ml-intern"]
    assert mode_of(saved) == expected_mode(saved, 0o600)

    target = use("ml-intern", "globex-ml").path
    assert target == home / "outputs" / "globex-ml" / "draft" / "resume.yaml"
    assert target.read_text(encoding="utf-8") == DOC
    # It is a draft, not a result: nothing claims it passed anything.
    assert not (target.parent / "report.json").exists()


@pytest.mark.parametrize("verdict", ["fail", "unknown"])
def test_a_draft_that_did_not_pass_is_not_a_shape_to_reuse(home: Path, verdict: str) -> None:
    """Mutation: save any draft -- a failing document becomes the start of the
    next five applications."""
    _draft(home, "acme-ml", verdict=verdict)
    with pytest.raises(TemplateError, match="did not pass"):
        save("acme-ml", "ml-intern")
    assert listing() == []


def test_an_existing_draft_is_not_replaced_without_asking(home: Path) -> None:
    _draft(home, "acme-ml")
    save("acme-ml", "ml-intern")
    other = _draft(home, "globex-ml")
    (other / "resume.yaml").write_text("identity: {name: Someone Else}\n", encoding="utf-8")
    with pytest.raises(TemplateError, match="already has a draft"):
        use("ml-intern", "globex-ml")
    assert "Someone Else" in (other / "resume.yaml").read_text(encoding="utf-8")
    use("ml-intern", "globex-ml", overwrite=True)
    assert (other / "resume.yaml").read_text(encoding="utf-8") == DOC


@pytest.mark.parametrize("name", ["../escape", "Name", "x" * 65, ""])
def test_a_template_name_that_is_not_one_is_refused(home: Path, name: str) -> None:
    _draft(home, "acme-ml")
    with pytest.raises(TemplateError, match="must be lowercase"):
        save("acme-ml", name)


def test_an_unknown_template_says_how_to_list_them(home: Path) -> None:
    with pytest.raises(TemplateError, match="callback template list"):
        use("missing", "acme-ml")


def test_a_document_edited_since_its_build_is_not_a_template(home: Path) -> None:
    """The verdict describes the bytes the build judged. Mutation: trust the
    verdict without comparing the hash -- an ungated document is saved."""
    draft = _draft(home, "acme-ml")
    (draft / "resume.yaml").write_text(DOC + "sections: []\n", encoding="utf-8")
    with pytest.raises(TemplateError, match="changed since it was gated"):
        save("acme-ml", "ml-intern")
    assert listing() == []


def test_using_a_template_clears_the_previous_build(home: Path) -> None:
    """A report describes one document; left beside another it is a judgement
    of something else, and `apply` reads it. Mutation: keep the artifacts --
    the old report.json and resume.pdf survive beside the new document."""
    _draft(home, "acme-ml")
    save("acme-ml", "ml-intern")
    target = _draft(home, "globex-ml", doc="identity: {name: Someone Else}\n")
    (target / "report.md").write_text("# PASS", encoding="utf-8")
    use("ml-intern", "globex-ml", overwrite=True)
    assert sorted(p.name for p in target.iterdir()) == ["origin.json", "resume.yaml"]


def test_using_a_template_clears_the_letter_and_answers_records_too(home: Path) -> None:
    """The letter and the form answers are checked against resume.yaml as well,
    and `apply` trusts their verdicts. Mutation: clear only the build's own
    artifacts -- a letter checked against the previous document survives."""
    from core.draft import GATE_RECORDS

    _draft(home, "acme-ml")
    save("acme-ml", "ml-intern")
    target = _draft(home, "globex-ml", doc="identity: {name: Someone Else}\n")
    for record in GATE_RECORDS:
        (target / record).write_bytes(b"old")
    assert len(list(target.iterdir())) > 3  # premise: the draft holds every record
    use("ml-intern", "globex-ml", overwrite=True)
    assert sorted(p.name for p in target.iterdir()) == ["origin.json", "resume.yaml"]


def test_a_report_without_a_document_hash_says_so(home: Path) -> None:
    """An older report is not an edited document, and telling the candidate to
    look for an edit that never happened wastes their time. Mutation: treat a
    missing hash as a mismatch -- the message says "has changed"."""
    draft = _draft(home, "acme-ml")
    (draft / "report.json").write_text(json.dumps({"verdict": "pass"}), encoding="utf-8")
    with pytest.raises(TemplateError, match="records no document hash"):
        save("acme-ml", "ml-intern")


def test_a_report_that_is_not_an_object_is_refused(home: Path) -> None:
    draft = _draft(home, "acme-ml")
    (draft / "report.json").write_text("null", encoding="utf-8")
    with pytest.raises(TemplateError, match="not readable"):
        save("acme-ml", "ml-intern")


def test_replacing_a_draft_keeps_what_it_held(home: Path) -> None:
    """Mutation: write over it -- the person's edits are gone, and so is the version that
    passed."""
    save("acme-ml", "ml-intern") if _draft(home, "acme-ml") else None
    other = _draft(home, "globex-ml", doc="identity: {name: Built}\n")
    job = other.parent
    (job / "passed.yaml").write_bytes(b"identity: {name: Built}\n")
    (other / "resume.yaml").write_bytes(b"identity: {name: Edited by hand}\n")

    use("ml-intern", "globex-ml", overwrite=True)

    kept = {p.name: p.read_bytes() for p in job.glob("*.yaml")}
    assert kept == {
        "replaced.yaml": b"identity: {name: Edited by hand}\n",
        "replaced-2.yaml": b"identity: {name: Built}\n",
    }
    use("ml-intern", "globex-ml", overwrite=True)
    assert {p.name for p in job.glob("*.yaml")} == set(kept), "the same version is not kept twice"


@pytest.mark.skipif(not WINDOWS, reason="only Windows refuses to delete an open file")
def test_a_template_is_not_used_while_the_draft_is_open(home: Path) -> None:
    """The draft keeps its own document. Mutation: write the document first."""
    _draft(home, "acme-ml")
    save("acme-ml", "ml-intern")
    mine = "identity: {name: Mine}\n"
    other = _draft(home, "globex-ml", doc=mine)
    with (other / "resume.pdf").open("rb"), pytest.raises(PermissionError):
        use("ml-intern", "globex-ml", overwrite=True)
    assert (other / "resume.yaml").read_text(encoding="utf-8") == mine


def test_the_command_and_the_tool_say_where_the_replaced_versions_are(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Mutation: leave out either line, or either key -- fails."""
    from core.cli import main
    from core.mcp_server import template_use

    _draft(home, "acme-ml")
    save("acme-ml", "ml-intern")
    replacing = ["template", "use", "ml-intern", "--job", "globex-ml", "--overwrite"]
    assert main(replacing) == 0
    assert "is kept in" not in capsys.readouterr().out, "there was nothing to replace"

    job = (home / "outputs" / "globex-ml").resolve()
    (job / "draft" / "resume.yaml").write_bytes(b"identity: {name: Edited}\n")
    (job / "passed.yaml").write_bytes(b"identity: {name: Built}\n")
    assert main(replacing) == 0
    said = capsys.readouterr().out
    assert f"the version this replaced is kept in {job / 'replaced.yaml'}\n" in said
    assert f"the last version that passed is kept in {job / 'replaced-2.yaml'}\n" in said

    # One version that is both is named once.
    for name in ("draft/resume.yaml", "passed.yaml"):
        (job / name).write_bytes(b"identity: {name: Built}\n")
    assert main(replacing) == 0
    assert capsys.readouterr().out.count("is kept in") == 1

    (job / "draft" / "resume.yaml").write_bytes(b"identity: {name: Edited}\n")
    told = template_use("ml-intern", "globex-ml", overwrite=True)
    assert told["edits_kept"] == str(job / "replaced.yaml") and told["passed_kept"] is None
    told = template_use("ml-intern", "globex-ml", overwrite=True)
    assert told["edits_kept"] is None, "the template's own text is not kept"
