"""`scripts/demo.py` reproduces the README's worked example, and the README still shows it."""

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


_SVG = "{http://www.w3.org/2000/svg}"


def _picture_lines(svg: str) -> list[str]:
    """The text of each `<text class="out">` line in the terminal picture, in order."""
    root = ElementTree.fromstring(svg)
    return ["".join(el.itertext()) for el in root.iter(f"{_SVG}text") if el.get("class") == "out"]


@pytest.mark.slow
def test_the_demo_matches_the_readme_and_the_picture(capsys: pytest.CaptureFixture[str]) -> None:
    """The demo passes, and the terminal picture at the top of the README
    (`docs/images/demo.svg`, drawn by `scripts/demo_svg.py`) shows exactly the
    lines it printed: none added, dropped, reordered or edited."""
    assert _demo().main([]) == 0
    out = capsys.readouterr().out
    assert "matches the README" in out
    picture = (ROOT / "docs" / "images" / "demo.svg").read_text(encoding="utf-8")
    assert _picture_lines(picture) == out.splitlines()
    assert "docs/images/demo.svg" in (ROOT / "README.md").read_text(encoding="utf-8")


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
    first build passes, which is not what the README shows."""
    demo = _demo()
    clean = tmp_path / "resume.yaml"
    kept = [x for x in demo.DRAFT.read_text(encoding="utf-8").splitlines() if "Kubernetes" not in x]
    clean.write_text("\n".join(kept) + "\n", encoding="utf-8")
    monkeypatch.setattr(demo, "DRAFT", clean)
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    assert demo.main([]) == 1
    assert "DOES NOT MATCH THE README" in capsys.readouterr().err
