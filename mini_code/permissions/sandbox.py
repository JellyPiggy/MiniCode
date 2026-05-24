from __future__ import annotations

import tempfile
from pathlib import Path


class PathSandbox:
    def __init__(self, project_root: str, extra_allowed: list[str] | None = None) -> None:
        root = Path(project_root).resolve()
        self._allowed_roots: list[Path] = [root, Path(tempfile.gettempdir()).resolve()]
        if extra_allowed:
            self._allowed_roots.extend(Path(path).resolve() for path in extra_allowed)

    @property
    def project_root(self) -> Path:
        return self._allowed_roots[0]

    def check(self, path: str) -> tuple[bool, str]:
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = self.project_root / candidate
        absolute_path = candidate.absolute()

        try:
            real_path = absolute_path.resolve(strict=True)
        except OSError:
            ancestor = absolute_path
            while not ancestor.exists():
                parent = ancestor.parent
                if parent == ancestor:
                    return False, f"Cannot resolve path: {path}"
                ancestor = parent
            try:
                resolved_ancestor = ancestor.resolve(strict=True)
            except OSError:
                return False, f"Cannot resolve path: {path}"
            real_path = resolved_ancestor / absolute_path.relative_to(ancestor)

        for root in self._allowed_roots:
            try:
                real_path.relative_to(root)
                return True, ""
            except ValueError:
                continue

        return False, f"Path {path} is outside the sandbox"
