from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mini_code.config import WorktreeConfig
from mini_code.worktree.slug import slugify


class WorktreeError(Exception):
    pass


@dataclass
class WorktreeRecord:
    name: str
    branch: str
    path: str
    base_ref: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    last_used_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class WorktreeManager:
    def __init__(
        self,
        root: str,
        config: WorktreeConfig | None = None,
        state_file: Path | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self.config = config or WorktreeConfig()
        self.state_file = state_file or self.root / ".mini_code" / "worktrees.json"
        self.worktrees_dir = self.root.parent / f"{self.root.name}-worktrees"

    def list(self) -> list[WorktreeRecord]:
        return list(self._load_state().values())

    def current(self, cwd: str | None = None) -> WorktreeRecord | None:
        current = Path(cwd or os.getcwd()).resolve()
        for record in self.list():
            try:
                current.relative_to(Path(record.path).resolve())
                return record
            except ValueError:
                continue
        return None

    def create(
        self,
        name: str,
        base_ref: str = "HEAD",
        branch: str | None = None,
    ) -> WorktreeRecord:
        self._ensure_git_repo()
        slug = slugify(name)
        branch_name = branch or f"mini-code/{slug}"
        path = self._unique_path(slug)
        self._run_git(["worktree", "add", "-b", branch_name, str(path), base_ref])
        record = WorktreeRecord(
            name=name,
            branch=branch_name,
            path=str(path),
            base_ref=base_ref,
        )
        self._copy_local_config(path)
        self._link_shared_directories(path)
        state = self._load_state()
        state[record.name] = record
        self._save_state(state)
        return record

    def mark_used(self, name: str) -> bool:
        state = self._load_state()
        record = state.get(name)
        if record is None:
            return False
        record.last_used_at = datetime.now(timezone.utc).isoformat()
        self._save_state(state)
        return True

    def cleanup_stale(self, cutoff_hours: int | None = None) -> list[WorktreeRecord]:
        cutoff = datetime.now(timezone.utc) - timedelta(
            hours=cutoff_hours or self.config.stale_cutoff_hours
        )
        state = self._load_state()
        removed: list[WorktreeRecord] = []
        for name, record in list(state.items()):
            try:
                last_used = datetime.fromisoformat(record.last_used_at)
            except ValueError:
                last_used = cutoff - timedelta(seconds=1)
            if last_used >= cutoff:
                continue
            self._remove_worktree(record)
            removed.append(record)
            state.pop(name, None)
        self._save_state(state)
        return removed

    def _ensure_git_repo(self) -> None:
        self._run_git(["rev-parse", "--show-toplevel"])

    def _run_git(self, args: list[str]) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=str(self.root),
            text=True,
            capture_output=True,
        )
        if result.returncode != 0:
            raise WorktreeError((result.stderr or result.stdout).strip())
        return result.stdout.strip()

    def _unique_path(self, slug: str) -> Path:
        self.worktrees_dir.mkdir(parents=True, exist_ok=True)
        path = self.worktrees_dir / slug
        counter = 2
        while path.exists():
            path = self.worktrees_dir / f"{slug}-{counter}"
            counter += 1
        return path

    def _copy_local_config(self, target: Path) -> None:
        source = self.root / ".mini_code" / "config.local.yaml"
        if not source.exists():
            return
        destination = target / ".mini_code" / "config.local.yaml"
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    def _link_shared_directories(self, target: Path) -> None:
        for relative in self.config.symlink_directories:
            source = self.root / relative
            destination = target / relative
            if not source.exists() or destination.exists():
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                destination.symlink_to(source, target_is_directory=source.is_dir())
            except OSError:
                continue

    def _remove_worktree(self, record: WorktreeRecord) -> None:
        path = Path(record.path)
        if not path.exists():
            return
        self._run_git(["worktree", "remove", "--force", str(path)])

    def _load_state(self) -> dict[str, WorktreeRecord]:
        if not self.state_file.exists():
            return {}
        try:
            raw = json.loads(self.state_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        records: dict[str, WorktreeRecord] = {}
        for name, data in raw.items():
            try:
                records[name] = WorktreeRecord(**data)
            except TypeError:
                continue
        return records

    def _save_state(self, records: dict[str, WorktreeRecord]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        data = {name: asdict(record) for name, record in records.items()}
        self.state_file.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
