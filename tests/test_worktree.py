from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_code.config import WorktreeConfig
from mini_code.worktree import WorktreeManager, slugify


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=str(repo), check=True, capture_output=True, text=True)


def _init_repo(path: Path) -> Path:
    repo = path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "mini-code@example.test")
    _git(repo, "config", "user.name", "Mini Code")
    (repo / "README.md").write_text("hello", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-m", "initial")
    return repo


def test_slugify_normalizes_names() -> None:
    assert slugify("Fix API: auth flow!") == "fix-api-auth-flow"
    assert slugify("!!!") == "task"


def test_worktree_manager_creates_and_lists_worktree(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    manager = WorktreeManager(repo, WorktreeConfig(symlink_directories=[]))

    record = manager.create("Fix API")

    assert record.branch == "mini-code/fix-api"
    assert Path(record.path).exists()
    assert (Path(record.path) / "README.md").exists()
    assert manager.list()[0].name == "Fix API"
    assert manager.current(record.path).name == "Fix API"

    subprocess.run(
        ["git", "worktree", "remove", "--force", record.path],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )


def test_worktree_manager_cleanup_stale(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    manager = WorktreeManager(repo, WorktreeConfig(symlink_directories=[]))
    record = manager.create("Old")
    state = manager._load_state()
    state["Old"].last_used_at = (
        datetime.now(timezone.utc) - timedelta(hours=48)
    ).isoformat()
    manager._save_state(state)

    removed = manager.cleanup_stale(cutoff_hours=1)

    assert [item.name for item in removed] == ["Old"]
    assert not Path(record.path).exists()
    assert manager.list() == []


def test_worktree_manager_copies_local_config(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    local_config = repo / ".mini_code" / "config.local.yaml"
    local_config.parent.mkdir()
    local_config.write_text("providers: []", encoding="utf-8")
    manager = WorktreeManager(repo, WorktreeConfig(symlink_directories=[]))

    record = manager.create("Config")

    assert (Path(record.path) / ".mini_code" / "config.local.yaml").exists()
    subprocess.run(
        ["git", "worktree", "remove", "--force", record.path],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
    )
