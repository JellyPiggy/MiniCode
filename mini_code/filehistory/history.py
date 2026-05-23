from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

MAX_SNAPSHOTS = 100


@dataclass
class Backup:
    backup_path: str
    version: int
    timestamp: float


@dataclass
class Snapshot:
    message_index: int
    user_text: str
    backups: dict[str, Backup] = field(default_factory=dict)
    timestamp: float = 0.0


class FileHistory:
    def __init__(self, base_dir: str, session_id: str) -> None:
        self._session_dir = (
            Path(base_dir) / ".mini_code" / "file-history" / session_id
        )
        self._session_dir.mkdir(parents=True, exist_ok=True)
        self._tracked: dict[str, int] = {}
        self._snapshots: list[Snapshot] = []
        self._lock = threading.Lock()

    def _backup_name(self, file_path: str, version: int) -> str:
        digest = hashlib.sha256(file_path.encode()).hexdigest()[:16]
        return f"{digest}@v{version}"

    def track_edit(self, path: str) -> None:
        with self._lock:
            absolute_path = str(Path(path).resolve())
            new_version = self._tracked.get(absolute_path, 0) + 1

            try:
                data = Path(absolute_path).read_bytes()
                backup_path = self._session_dir / self._backup_name(
                    absolute_path,
                    new_version,
                )
                backup_path.write_bytes(data)
            except FileNotFoundError:
                pass

            self._tracked[absolute_path] = new_version

    def make_snapshot(self, msg_index: int, user_text: str) -> None:
        with self._lock:
            backups: dict[str, Backup] = {}
            for path, version in self._tracked.items():
                backup_path = self._session_dir / self._backup_name(path, version)
                if not backup_path.exists():
                    try:
                        backup_path.write_bytes(Path(path).read_bytes())
                    except (FileNotFoundError, OSError):
                        pass
                backups[path] = Backup(
                    backup_path=str(backup_path),
                    version=version,
                    timestamp=time.time(),
                )

            self._snapshots.append(
                Snapshot(
                    message_index=msg_index,
                    user_text=user_text,
                    backups=backups,
                    timestamp=time.time(),
                )
            )
            if len(self._snapshots) > MAX_SNAPSHOTS:
                self._snapshots = self._snapshots[-MAX_SNAPSHOTS:]

    def get_snapshots(self) -> list[Snapshot]:
        with self._lock:
            return list(self._snapshots)

    def has_snapshots(self) -> bool:
        with self._lock:
            return bool(self._snapshots)

    def rewind(self, snapshot_index: int) -> list[str]:
        with self._lock:
            if snapshot_index < 0 or snapshot_index >= len(self._snapshots):
                return []

            target = self._snapshots[snapshot_index]
            changed: list[str] = []

            for file_path, backup in target.backups.items():
                backup_path = Path(backup.backup_path)
                try:
                    backup_data = backup_path.read_bytes()
                except FileNotFoundError:
                    file = Path(file_path)
                    if file.exists():
                        file.unlink()
                        changed.append(file_path)
                    continue

                file = Path(file_path)
                try:
                    current_data = file.read_bytes()
                except FileNotFoundError:
                    current_data = b""

                if current_data != backup_data:
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_bytes(backup_data)
                    changed.append(file_path)

            self._snapshots = self._snapshots[: snapshot_index + 1]
            for file_path, backup in target.backups.items():
                self._tracked[file_path] = backup.version

            return changed
