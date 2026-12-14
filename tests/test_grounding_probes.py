"""The committed grounding-probe results are what the gate produces today."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest
import yaml

from core.factscmd import add_from_file, check_facts
from core.paths import ensure_home

ROOT = Path(__file__).resolve().parent.parent


def _probes() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "probe_grounding", ROOT / "scripts" / "probe_grounding.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_results_csv_is_current(capsys: pytest.CaptureFixture[str]) -> None:
    """A change to the grounding gate that moves any probe's outcome fails here
    until both results files, and the README figures drawn from them, are
    regenerated."""
    assert _probes().main(["--check"]) == 0, capsys.readouterr().out


def test_both_versions_hold_the_same_cases_and_labels() -> None:
    """The second version corrects facts only. A label edited in one file and
    not the other would make the two tables measure different questions."""
    probes = _probes()
    assert probes.load("v1")["cases"] == probes.load("v2")["cases"]


def _facts_check_problems(
    version: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> dict[str, list[str]]:
    """What `callback facts check` reports for the probe facts of `version`,
    loaded into an empty data home as unconfirmed drafts."""
    monkeypatch.setenv("CALLBACK_HOME", str(tmp_path / f"cb-{version}"))
    ensure_home()
    bodies = cast("dict[str, dict[str, object]]", _probes().load(version)["facts"])
    draft = {"source": "import:probes.yaml", "trust": "import_unconfirmed"}
    listed = [{**body, "id": fid, "provenance": draft} for fid, body in bodies.items()]
    path = tmp_path / f"facts-{version}.yaml"
    path.write_text(yaml.safe_dump(listed), encoding="utf-8")
    added, rejected = add_from_file(path)
    assert rejected == [] and sorted(added) == sorted(bodies)
    checked = check_facts([])
    detail = {fid for fid, body in bodies.items() if body["kind"] == "experience_detail"}
    assert set(checked.checked) == detail, "every detail fact was looked at"
    return checked.problems


def test_every_current_probe_fact_passes_facts_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A probe fact that fails the check a candidate runs before confirming is
    not a fact a candidate could have confirmed, and an outcome resting on it
    measures the fixture. Premise: the first version's `offaws` and `churn`
    fail that check, which is why the second version exists; if they ever
    pass, this test is not looking at what it claims to."""
    first = _facts_check_problems("v1", tmp_path, monkeypatch)
    assert sorted(first) == ["churn", "offaws"]
    assert _facts_check_problems("v2", tmp_path, monkeypatch) == {}


def test_the_readme_table_is_the_gates_table() -> None:
    """The README prints the probe table; a gate change that moves a count
    must move it there too. Lines are compared whole: a substring test passed
    with the README's last count edited from 10 to 100. Mutation: edit one
    README count, including by appending a digit -- this fails."""
    probes = _probes()
    readme = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
    rows = [line for line in probes.table(probes.run()).splitlines() if not line.startswith("-")]
    for line in rows:
        assert line in readme, line


def test_every_group_has_both_labels() -> None:
    """A group with only one label could show no false fails or no misses
    simply because it has nothing that could produce them."""
    rows = _probes().run()
    for group in {r["group"] for r in rows}:
        labels = {r["label"] for r in rows if r["group"] == group}
        assert labels == {"supported", "unsupported"}, group
