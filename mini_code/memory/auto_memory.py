from __future__ import annotations

from pathlib import Path

USER_MEMORIES_RELPATH = ".mini_code/memories.md"
PROJECT_MEMORIES_RELPATH = ".mini_code/memories.md"


class MemoryManager:
    def __init__(self, project_root: str) -> None:
        self._user_path = Path.home() / USER_MEMORIES_RELPATH
        self._project_path = Path(project_root) / PROJECT_MEMORIES_RELPATH

    @property
    def user_path(self) -> Path:
        return self._user_path

    @property
    def project_path(self) -> Path:
        return self._project_path

    def load(self) -> str:
        sections: list[str] = []
        for path in (self._user_path, self._project_path):
            if path.exists():
                content = path.read_text(encoding="utf-8").strip()
                if content:
                    sections.append(content)
        return "\n\n".join(sections)

    def remember(self, content: str, scope: str = "project") -> Path:
        path = self._user_path if scope == "user" else self._project_path
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        prefix = "\n" if existing and not existing.endswith("\n") else ""
        path.write_text(existing + prefix + content.strip() + "\n", encoding="utf-8")
        return path

    def clear(self) -> None:
        for path in (self._user_path, self._project_path):
            if path.exists():
                path.write_text("", encoding="utf-8")

    def get_display_text(self) -> str:
        parts: list[str] = []
        if self._user_path.exists():
            content = self._user_path.read_text(encoding="utf-8").strip()
            if content:
                parts.append(f"[user] {self._user_path}\n{content}")
        if self._project_path.exists():
            content = self._project_path.read_text(encoding="utf-8").strip()
            if content:
                parts.append(f"[project] {self._project_path}\n{content}")
        return "\n\n".join(parts) if parts else "No memories yet."
