from __future__ import annotations

from pathlib import Path


class FileStateCache:
    def __init__(self) -> None:
        self._cache: dict[str, tuple[str, int]] = {}

    def record(self, path: str, content: str, mtime_ns: int) -> None:
        self._cache[path] = (content, mtime_ns)

    def check(self, path: str) -> tuple[bool, str]:
        entry = self._cache.get(path)
        if entry is None:
            return (
                False,
                "Error: file has not been read yet. Read it first before editing.",
            )

        _, cached_mtime_ns = entry
        try:
            current_mtime_ns = Path(path).stat().st_mtime_ns
        except OSError:
            return True, ""

        if current_mtime_ns != cached_mtime_ns:
            return (
                False,
                "Error: file has been modified since last read. Read it again before editing.",
            )

        return True, ""

    def update(self, path: str) -> None:
        try:
            file_path = Path(path)
            content = file_path.read_text(encoding="utf-8")
            mtime_ns = file_path.stat().st_mtime_ns
            self._cache[path] = (content, mtime_ns)
        except OSError:
            self._cache.pop(path, None)
