"""A summary at the top of a resume, held to what a bullet is held to, everywhere it prints."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pdfplumber
import pytest
import yaml

from core.checks.claims import check_claims
from core.checks.lints import check_lints
from core.checks.roundtrip import check_roundtrip
from core.cli import main
from core.export.text import check_text_export, to_text
from core.factscmd import add_from_file, check_facts, confirm
from core.gates import run_gates
from core.paths import ensure_home
from core.profile.models import Fact, FactKind, Provenance, Trust
from core.profile.store import load_facts, save_facts
from core.render.typst import build_source, compile_source, render
from core.resume.models import Bullet, ResumeDoc
from core.review import grouped
from tests.test_build import FACTS as BASE
from tests.test_build import sample_doc

CONFIRMED = Provenance(source="user:x", trust=Trust.USER_CONFIRMED)
GOAL = Fact(
    id="goal",
    kind=FactKind.SUMMARY,
    text="Science teacher moving into data analysis",
    provenance=CONFIRMED,
)
FACTS = {**BASE, "goal": GOAL}
SUMMARY = [Bullet(text=GOAL.text, sources=["goal"])]


def _doc(*summary: Bullet) -> ResumeDoc:
    return sample_doc().model_copy(update={"summary": list(summary)})


def _judged(doc: ResumeDoc, tmp_path: Path, facts: dict[str, Fact] = FACTS) -> dict[str, Any]:
    pdf = tmp_path / "r.pdf"
    render(doc, pdf)
    return {o.gate: o for o in run_gates(doc, facts, pdf).outcomes}


@pytest.mark.slow
def test_a_summary_reaches_the_page_the_report_and_the_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    save_facts(FACTS)
    path = home / "outputs" / "x" / "draft" / "resume.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(yaml.safe_dump(_doc(*SUMMARY).model_dump(mode="json")), encoding="utf-8")
    # A warning, not a refusal: the sentence holds nothing specific, as for a bullet.
    assert main(["build", str(path), "--job", "x"]) == 1
    report = (path.parent / "report.md").read_text(encoding="utf-8")
    assert f"- summary, sentence 1: {GOAL.text}\n  - fact: {GOAL.text}" in report
    assert "style: summary, sentence 1: no number" in report

    folder = tmp_path / "theirs"
    folder.mkdir()
    assert main(["copy", "x", "--to", str(folder)]) == 0
    (beside,) = folder.glob("*report.txt")
    assert f"\nSummary\n  - {GOAL.text}\n      fact: {GOAL.text}\n" in beside.read_text("utf-8")
    (pdf,) = folder.glob("*.pdf")
    with pdfplumber.open(str(pdf)) as pages:
        text = pages.pages[0].extract_text()
    assert text.index("SUMMARY") < text.index(f"{GOAL.text}.") < text.index("EXPERIENCE")

    said = io.StringIO()
    monkeypatch.setattr("sys.stdout", said)
    assert main(["export", str(path)]) == 0
    assert f"\nSUMMARY\n{GOAL.text}.\n\n" in said.getvalue()


@pytest.mark.slow
@pytest.mark.parametrize(
    ("sentence", "gate", "said"),
    [
        (Bullet(text="Cut a queue to 900 items", sources=["queue"]), "grounding", "'900'"),
        (Bullet(text="Works in Kubernetes", sources=["queue"]), "grounding", "Kubernetes"),
        (Bullet(text="Worked with Google", sources=["queue"]), "grounding", "'Google'"),
        (Bullet(text="Award winning", sources=["queue"]), "grounding", "Award"),
        (Bullet(text="Teacher", sources=["nothing"]), "grounding", "unknown fact"),
        (Bullet(text="Results-driven teacher", sources=["goal"]), "style", "stock phrase"),
        (Bullet(text="A teacher. Google hired them", sources=["goal"]), "claims", "one sentence"),
        (Bullet(text="A teacher.Google", sources=["goal"]), "claims", "one sentence"),
        (Bullet(text="Uses SQL", sources=["none"]), "claims", "don't have"),
        (Bullet(text="Teacher", sources=["waiting"]), "grounding", "not confirmed"),
    ],
)
def test_a_sentence_is_refused_for_what_a_bullet_is(
    sentence: Bullet, gate: str, said: str, tmp_path: Path
) -> None:
    """Mutation: ground `doc.bullets()` instead of `doc.statements()` -- fails."""
    facts = {
        **FACTS,
        "none": GOAL.model_copy(
            update={"id": "none", "kind": FactKind.ABSENT, "text": "No SQL", "entities": ["SQL"]}
        ),
        "waiting": GOAL.model_copy(
            update={
                "id": "waiting",
                "provenance": Provenance(source="import:x", trust=Trust.IMPORT_UNCONFIRMED),
            }
        ),
    }
    outcome = _judged(_doc(sentence), tmp_path, facts)[gate]
    assert outcome.verdict == "fail"
    assert any(f.startswith("summary, sentence 1: ") and said in f for f in outcome.findings), (
        outcome.findings
    )


def _opens(text: str, *sources: str, **more: Fact) -> tuple[str, list[str]]:
    """Grounding's verdict on a one-sentence summary, and what style asks to be looked at."""
    from core.checks.style import resume_findings
    from core.gates import _grounding  # pyright: ignore[reportPrivateUsage]

    facts = {**FACTS, **more}
    doc = _doc(Bullet(text=text, sources=list(sources)))
    grounding, _ = _grounding(doc, facts)
    _, warns = resume_findings(doc, facts, None)
    return grounding.verdict, [w for w in warns if "may be a name" in w]


def test_a_summary_may_not_open_with_a_name_nothing_backs() -> None:
    """The reviewer's sentence passed every gate. Mutation: drop `opening` from
    the grounding gate -- every one of these passes."""
    rest = "engineer who cut a review queue to 300 items using Python"
    known = {
        "other": GOAL.model_copy(
            update={"id": "other", "kind": FactKind.EXPERIENCE, "organization": "Brightwater Labs"}
        )
    }
    for name in (
        "Google",
        "Google's",
        "Google-trained",
        "\u201cGoogle\u201d",
        "- Google",
        "LinkedIn",
    ):
        assert _opens(f"{name} {rest}", "queue") == ("fail", []), name
    assert _opens(f"Brightwater {rest}", "queue", **known) == ("fail", [])
    # Backed by the fact it cites, it stands.
    assert _opens(f"Brightwater {rest}", "queue", "other", **known) == ("pass", [])


@pytest.mark.parametrize(
    ("opens", "name"),
    [
        ("eBay", "eBay"),
        ("eBay's", "eBay"),
        ("iRobot", "iRobot"),
        ("ex-Google", "Google"),
        ("Ex-Google", "Google"),
        ("ex-eBay", "eBay"),
    ],
)
def test_a_name_behind_a_small_first_letter_is_refused(opens: str, name: str) -> None:
    """Mutation: return when the first word starts in lowercase -- all but "Ex-Google"
    pass unreported."""
    rest = "engineer who cut a review queue to 300 items using Python"
    assert _opens(f"{opens} {rest}", "queue") == ("fail", [])
    # Backed by the fact it cites, each spelling stands.
    past = GOAL.model_copy(
        update={
            "id": "past",
            "kind": FactKind.EXPERIENCE,
            "text": f"Engineer at {name}",
            "organization": name,
            "entities": [name],
        }
    )
    assert _opens(f"{opens} {rest}", "queue", "past", past=past) == ("pass", [])


@pytest.mark.parametrize("name", ["3M Company", "7-Eleven", "23andMe", "AT&T"])
def test_a_summary_may_open_with_an_employer_that_opens_with_a_digit(name: str) -> None:
    """Mutation: judge the first word before looking for listed names -- "23andMe" is
    refused as "andMe"."""
    past = GOAL.model_copy(
        update={"id": "past", "kind": FactKind.EXPERIENCE, "text": "Engineer", "organization": name}
    )
    for text in (f"{name} engineer moving into teaching", f"Engineer at {name}"):
        assert _opens(text, "goal", "past", past=past) == ("pass", []), text
        assert _opens(text, "goal", past=past)[0] == "fail", text


@pytest.mark.parametrize("opens", ["x.AI", "éBay", "ex\u2010eBay", "ex\u2011eBay", "ex\u2013eBay"])
def test_no_spelling_of_a_small_first_letter_is_silent(opens: str) -> None:
    """Mutation: look for [a-z][A-Z] and split on "-" only -- each passes unreported."""
    assert _opens(f"{opens} engineer who cut a review queue to 300 items", "queue")[0] == "fail"


def test_ecommerce_is_the_facts_e_commerce() -> None:
    shop = GOAL.model_copy(update={"id": "shop", "text": "Ran an e-commerce shop"})
    assert _opens("eCommerce manager", "shop", shop=shop) == ("pass", [])
    assert _opens("eCommerce manager", "goal")[0] == "fail"
    bay = GOAL.model_copy(update={"id": "bay", "text": "Rowed across the bay"})
    assert _opens("eBay seller", "bay", bay=bay)[0] == "fail"


def test_a_small_first_letter_is_never_a_way_past_the_report() -> None:
    """Mutation: judge only the parts that hold a capital -- "google" is silent."""
    rest = "engineer who cut a review queue to 300 items using Python"
    for opens, name in (("ex-Brightwater", "Brightwater"), ("google", "google")):
        verdict, look = _opens(f"{opens} {rest}", "queue")
        assert verdict == "pass" and len(look) == 1 and repr(name) in look[0], opens
    for opens in ("ex-military", "e-commerce", "mid-career", "today's"):
        assert _opens(f"{opens} {rest}", "queue") == ("pass", []), opens


def test_a_first_word_that_may_be_a_name_is_reported_and_an_ordinary_one_is_not() -> None:
    """Mutation: pass what is on neither list -- the first two are silent."""
    rest = "engineer who cut a review queue to 300 items using Python"
    for word in ("Brightwater", "Zealous"):
        verdict, look = _opens(f"{word} {rest}", "queue")
        assert verdict == "pass" and len(look) == 1 and repr(word) in look[0]
    for word in ("Experienced", "Self-taught", "Data", "An", "Python", "300-item", "experienced"):
        assert _opens(f"{word} {rest}", "queue") == ("pass", []), word


def test_a_bullets_first_word_is_judged_as_before() -> None:
    from core.gates import _grounding  # pyright: ignore[reportPrivateUsage]

    doc = sample_doc()
    doc.sections[0].entries[0].bullets.append(Bullet(text="Google cut it", sources=["queue"]))
    assert _grounding(doc, FACTS)[0].verdict == "pass"


def test_the_two_lists_share_no_word() -> None:
    from core.checks.openers import KNOWN_NAMES, ORDINARY

    assert KNOWN_NAMES.isdisjoint(ORDINARY)
    assert all(w == w.casefold() for w in KNOWN_NAMES | ORDINARY)


def test_every_sentence_cites_a_fact_and_a_bullet_may_not_cite_the_summarys() -> None:
    with pytest.raises(ValueError, match="at least 1 item"):
        Bullet(text="Teacher", sources=[])
    doc = sample_doc()
    doc.sections[0].entries[0].bullets.append(Bullet(text=GOAL.text, sources=["goal"]))
    assert any("belong to no fact of this entry" in f for f in check_claims(doc, FACTS).findings)


@pytest.mark.slow
def test_prose_that_names_everything_below_it_does_not_stand_in_for_it(tmp_path: Path) -> None:
    """A long summary that holds the employer, the city and the word
    "experience". Mutation: start the anchors at the top of the page -- the
    first entry is placed in the summary and an honest page fails; start the
    sections there -- the lost title below is found in the prose."""
    doc = sample_doc()
    entry = doc.sections[0].entries[0]
    prose = (
        f"Experience at {entry.heading} in Boston, MA as a {entry.subheading}, with years of "
        "teaching science to people of every age before that and a habit of writing things down"
    )
    doc = doc.model_copy(update={"summary": [Bullet(text=prose, sources=["role"])] * 2})
    pdf = tmp_path / "r.pdf"
    render(doc, pdf)
    honest = check_roundtrip(doc, pdf)
    assert (honest.verdict, honest.char_ratio) == ("pass", 1.0), honest.findings

    source = build_source(doc)
    title = doc.sections[0].title
    for value, field in ((title, "section_title[0]"), (entry.heading, "declared reading order")):
        lost = source.replace(f'\\"{value}\\"', '\\"Qqq\\"')
        assert lost != source, "premise: the page has lost it"
        compile_source(lost, pdf)
        result = check_roundtrip(doc, pdf)
        assert result.verdict == "fail" and field in str(result.findings), (value, result.findings)
    lost = source.replace("a habit of writing", "a dislike of writing")
    compile_source(lost, pdf)
    assert "summary" in str(check_roundtrip(doc, pdf).findings)


def test_the_summarys_rows_are_counted_as_they_were_matched() -> None:
    """Two rows that end in a spaced dash. Mutation: estimate the end from the
    lengths -- the section title after the summary is swallowed."""
    from core.checks.roundtrip import _summary_span  # pyright: ignore[reportPrivateUsage]

    doc = _doc(Bullet(text="Taught - led - wrote", sources=["goal"]))
    flat = ["Dana Vex", "SUMMARY", "Taught -", "led -", "wrote.", "EXPERIENCE", "Northwind"]
    assert _summary_span(doc, flat, []) == (1, 2, 5)


def test_the_text_export_notices_a_lost_summary_and_is_not_misled_by_one() -> None:
    doc = sample_doc()
    heading = doc.sections[0].entries[0].heading
    doc = doc.model_copy(update={"summary": [Bullet(text=f"Years at {heading}", sources=["role"])]})
    text = to_text(doc)
    assert check_text_export(doc, text) == ("pass", [])
    assert check_text_export(doc, text.replace("Years", "Weeks"))[0] == "fail"
    cut = text.replace(f"{heading} |", "Someone |")
    assert cut != text and check_text_export(doc, cut)[0] == "fail"


@pytest.mark.slow
def test_a_long_summary_warns_and_a_document_without_one_is_unchanged(tmp_path: Path) -> None:
    pdf = tmp_path / "r.pdf"
    for summary, warned in ((SUMMARY * 3, False), (SUMMARY * 4, True)):
        doc = _doc(*summary)
        render(doc, pdf)
        rules = [lint.rule for lint in check_lints(doc, pdf)]
        assert ("summary_too_long" in rules) is warned
    render(sample_doc(), pdf)
    with pdfplumber.open(str(pdf)) as pages:
        assert "SUMMARY" not in pages.pages[0].extract_text()


def test_sentences_never_run_together() -> None:
    doc = _doc(*(Bullet(text=t, sources=["goal"]) for t in ("One  thing", "Two.", "Three\n3!")))
    assert doc.summary_text == "One thing. Two. Three 3!"


def test_a_drafted_summary_is_checked_and_reviewed_as_its_own_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / "cb"))
    home = ensure_home()
    draft = {"source": "import:x.pdf", "trust": "import_unconfirmed"}
    bodies = [
        f.model_dump(mode="json", exclude_none=True) | {"provenance": draft} for f in FACTS.values()
    ]
    path = home / "inbox" / "d.yaml"
    path.write_text(yaml.safe_dump(bodies), encoding="utf-8")
    assert main(["facts", "add", str(path)]) == 0
    assert "goal: a build would refuse" not in capsys.readouterr().err
    facts = load_facts()
    headings = [g.heading for g in grouped(facts.values(), facts)]
    assert headings[:2] == ["Your contact details", "Your summary, the lines at the top"]
    assert check_facts(["goal"]).checked == ["goal"]
    phrase = bodies[-1] | {"id": "p", "text": "Results-driven teacher in NATO"}
    path.write_text(yaml.safe_dump([phrase]), encoding="utf-8")
    capsys.readouterr()
    assert main(["facts", "add", str(path)]) == 0
    said = capsys.readouterr().err
    assert "'Results-driven' is a stock phrase" in said and "NATO" in said
    add_from_file(path)

    class Yes(io.StringIO):
        def readline(self, size: int = -1, /) -> str:
            return "y\n"

    assert "goal" in confirm([], open_tty=Yes)
