from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from mini_code.filehistory import FileHistory
from mini_code.tools import create_default_registry
from mini_code.tools.bash import Bash, Params as BashParams
from mini_code.tools.glob import Glob, Params as GlobParams
from mini_code.tools.grep import Grep, Params as GrepParams


def test_default_registry_includes_shell_and_search_tools() -> None:
    registry = create_default_registry()

    assert registry.get("Bash") is not None
    assert registry.get("Glob") is not None
    assert registry.get("Grep") is not None


def test_bash_returns_stdout() -> None:
    command = f'{sys.executable} -c "print(123)"'

    result = asyncio.run(Bash().execute(BashParams(command=command, timeout=5)))

    assert result.is_error is False
    assert "STDOUT:" in result.output
    assert "123" in result.output


def test_bash_marks_nonzero_exit_as_error() -> None:
    command = f'{sys.executable} -c "import sys; sys.exit(3)"'

    result = asyncio.run(Bash().execute(BashParams(command=command, timeout=5)))

    assert result.is_error is True


def test_glob_finds_matching_files(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("print('a')", encoding="utf-8")
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")

    result = asyncio.run(
        Glob().execute(GlobParams(pattern="**/*.py", path=str(tmp_path)))
    )

    assert result.output == "a.py"


def test_grep_finds_regex_matches(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("needle\nnope\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("needle\n", encoding="utf-8")

    result = asyncio.run(
        Grep().execute(
            GrepParams(pattern="needle", path=str(tmp_path), include="*.py")
        )
    )

    assert result.output == "a.py:1:needle"


def test_grep_rejects_invalid_regex(tmp_path: Path) -> None:
    result = asyncio.run(
        Grep().execute(GrepParams(pattern="[", path=str(tmp_path)))
    )

    assert result.is_error is True
    assert "invalid regex" in result.output


def test_file_history_rewinds_tracked_edit(tmp_path: Path) -> None:
    path = tmp_path / "sample.txt"
    path.write_text("before", encoding="utf-8")
    history = FileHistory(str(tmp_path), "session-1")

    history.track_edit(str(path))
    history.make_snapshot(0, "change sample")
    path.write_text("after", encoding="utf-8")

    changed = history.rewind(0)

    assert str(path.resolve()) in changed
    assert path.read_text(encoding="utf-8") == "before"
    assert history.has_snapshots() is True
