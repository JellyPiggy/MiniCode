from __future__ import annotations

from pathlib import Path

MAX_INCLUDE_DEPTH = 5
INCLUDE_PREFIX = "@include "


def process_includes(
    content: str,
    base_dir: Path,
    project_root: Path,
    depth: int = 0,
) -> str:
    if depth >= MAX_INCLUDE_DEPTH:
        return content

    resolved_root = project_root.resolve()
    result: list[str] = []

    for line in content.split("\n"):
        stripped = line.strip()
        if not stripped.startswith(INCLUDE_PREFIX):
            result.append(line)
            continue

        relative_path = stripped[len(INCLUDE_PREFIX) :].strip()
        absolute_path = (base_dir / relative_path).resolve()

        try:
            absolute_path.relative_to(resolved_root)
        except ValueError:
            result.append("<!-- @include blocked: path outside project -->")
            continue

        if not absolute_path.exists() or not absolute_path.is_file():
            result.append("<!-- @include skipped: file not found -->")
            continue

        included = absolute_path.read_text(encoding="utf-8")
        result.append(
            process_includes(
                included,
                absolute_path.parent,
                project_root,
                depth + 1,
            )
        )

    return "\n".join(result)


def load_instructions(project_root: str) -> str:
    root = Path(project_root)
    home = Path.home()

    paths = [
        root / "MINI_CODE.md",
        root / ".mini_code" / "MINI_CODE.md",
        home / ".mini_code" / "MINI_CODE.md",
    ]

    sections: list[str] = []
    for path in paths:
        if path.exists() and path.is_file():
            content = path.read_text(encoding="utf-8")
            sections.append(process_includes(content, path.parent, root))

    return "\n---\n".join(sections)
