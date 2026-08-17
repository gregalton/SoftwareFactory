from __future__ import annotations

from pathlib import Path

import pytest

from software_factory.workspace import PolicyViolation, Workspace


@pytest.fixture()
def ws(tmp_path: Path) -> Workspace:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "app.py").write_text("x = 1\n")
    (tmp_path / "tests" / "test_app.py").write_text("def test_x(): pass\n")
    (tmp_path / ".env").write_text("SECRET=hunter2\n")
    return Workspace(
        root=tmp_path,
        protected_paths=[".env", ".git/**"],
        allowed_commands=["python3", "ls"],
        deny_write_globs=["tests/**", "**/test_*.py"],
        read_only=False,
    )


def test_protected_paths_cannot_be_read_or_written(ws: Workspace) -> None:
    with pytest.raises(PolicyViolation):
        ws.read_file(".env")
    with pytest.raises(PolicyViolation):
        ws.write_file(".env", "SECRET=leaked")


def test_coder_cannot_edit_the_tests(ws: Workspace) -> None:
    with pytest.raises(PolicyViolation, match="report it upstream"):
        ws.write_file("tests/test_app.py", "def test_x(): assert True\n")
    # ...but reading them is the whole point.
    assert "test_x" in ws.read_file("tests/test_app.py")


def test_paths_cannot_escape_the_repository(ws: Workspace) -> None:
    with pytest.raises(PolicyViolation, match="escapes"):
        ws.read_file("../../etc/passwd")


def test_read_only_workspace_refuses_writes(tmp_path: Path) -> None:
    ws = Workspace(root=tmp_path, read_only=True)
    with pytest.raises(PolicyViolation, match="read-only"):
        ws.write_file("notes.md", "hello")


def test_commands_are_allowlisted(ws: Workspace) -> None:
    with pytest.raises(PolicyViolation, match="not on the allowed list"):
        ws.run("rm -rf /")
    result = ws.run("python3 -c 'print(41+1)'")
    assert result.ok and "42" in result.stdout


def test_write_then_read_round_trip(ws: Workspace) -> None:
    message = ws.write_file("src/new.py", "y = 2\n")
    assert "created src/new.py" in message
    assert ws.read_file("src/new.py") == "y = 2\n"
