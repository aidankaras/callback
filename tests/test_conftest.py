"""The suite's own temporary folder, on the platform where it has to be chosen."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import folder_name


def test_two_checkouts_never_share_a_folder_and_none_has_a_space() -> None:
    """Mutation: name it after the user alone -- two runs at once empty each
    other's folder, and this fails."""
    one = folder_name("Dana Vex", Path("C:/work/callback"))
    two = folder_name("Dana Vex", Path("C:/work/callback/.claude/worktrees/x y"))
    assert one != two and one == folder_name("Dana Vex", Path("C:/work/callback"))
    assert not any(c.isspace() for c in one + two)
