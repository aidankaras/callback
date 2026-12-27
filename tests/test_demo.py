"""`scripts/demo.py` builds the documented worked example, and the documents still show it."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _demo() -> ModuleType:
    spec = importlib.util.spec_from_file_location("demo", ROOT / "scripts" / "demo.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_documented_example_is_what_the_demo_checks() -> None:
    """If the example in `docs/how-it-works.md` changes, the demo's expectations must change
    with it, or this fails; the demo then checks those against the code.
    Lines are compared whole, so text added to the end of a line there
    fails too, which a substring test would let through."""
    demo = _demo()
    page = (ROOT / "docs" / "how-it-works.md").read_text(encoding="utf-8")
    lines = page.splitlines()
    for line in demo.EXPECTED_FIX_FIRST:
        assert line in lines, line
    for gate, verdict in demo.EXPECTED_FAIL.items():
        assert f"  {gate:<10} {verdict}" in lines, (gate, verdict)
    assert "scripts/demo.py" in page
    # What it shows of the second reader's list is in the recording's text, line by line.
    text = (ROOT / "docs/images/demo.txt").read_text(encoding="utf-8")
    shown = page[page.index("LINES TO READ AGAIN") :].partition("\n```")[0]
    assert shown.count("\n") >= 4 and shown in text


_SVG = "{http://www.w3.org/2000/svg}"


def _picture_lines(svg: str) -> list[str]:
    """The text of each `<text class="out">` line in the recording, in order."""
    root = ElementTree.fromstring(svg)
    return ["".join(el.itertext()) for el in root.iter(f"{_SVG}text") if el.get("class") == "out"]


@pytest.mark.slow
def test_the_demo_matches_the_readme_and_the_picture(capsys: pytest.CaptureFixture[str]) -> None:
    """The demo passes, and the recording in the README (`docs/images/demo.svg`, drawn by
    `scripts/demo_svg.py`) and its text version hold exactly the lines it printed: none
    added, dropped, reordered or edited."""
    assert _demo().main([]) == 0
    out, said = capsys.readouterr()
    # The script's own word on the run is no output of callback's, so the recording leaves it out.
    assert "as documented" in said and "as documented" not in out
    picture = (ROOT / "docs" / "images" / "demo.svg").read_text(encoding="utf-8")
    assert _picture_lines(picture) == out.splitlines()
    assert (ROOT / "docs" / "images" / "demo.txt").read_text(encoding="utf-8") == out
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "docs/images/demo.svg" in readme and "docs/images/demo.txt" in readme


def test_the_picture_comparison_sees_an_edited_line() -> None:
    """The comparison above can fail: one verdict changed inside the picture
    changes what `_picture_lines` returns, colour markup and all."""
    picture = (ROOT / "docs" / "images" / "demo.svg").read_text(encoding="utf-8")
    lines = _picture_lines(picture)
    assert "  claims     fail" in lines
    edited = picture.replace('<tspan fill="#ff7b72">fail</tspan>', "pass", 1)
    assert edited != picture
    assert _picture_lines(edited) != lines


@pytest.mark.slow
def test_the_demo_fails_when_the_example_no_longer_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The demo's check can fail: pointed at a draft with nothing invented, the
    first build passes, which is not what the documents show."""
    demo = _demo()
    clean = tmp_path / "resume.yaml"
    kept = [x for x in demo.DRAFT.read_text(encoding="utf-8").splitlines() if "Kubernetes" not in x]
    clean.write_text("\n".join(kept) + "\n", encoding="utf-8")
    monkeypatch.setattr(demo, "DRAFT", clean)
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    assert demo.main([]) == 1
    assert "NOT AS DOCUMENTED" in capsys.readouterr().err
