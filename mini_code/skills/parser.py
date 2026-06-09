from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class SkillParseError(Exception):
    pass


@dataclass
class Skill:
    name: str
    description: str
    body: str
    path: Path
    tags: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def summary_line(self) -> str:
        return f"- {self.name}: {self.description or 'No description'}"


def parse_skill_file(path: Path) -> Skill:
    if not path.exists() or not path.is_file():
        raise SkillParseError(f"Skill file not found: {path}")
    return parse_skill_markdown(path.read_text(encoding="utf-8"), path)


def parse_skill_markdown(content: str, path: Path | None = None) -> Skill:
    skill_path = path or Path("SKILL.md")
    metadata, body = _split_front_matter(content)
    name = str(metadata.get("name") or skill_path.parent.name).strip()
    description = str(metadata.get("description") or _first_heading(body) or "").strip()
    if not name:
        raise SkillParseError(f"Skill at {skill_path} is missing a name")

    return Skill(
        name=name,
        description=description,
        body=body.strip(),
        path=skill_path,
        tags=_as_string_list(metadata.get("tags", []), "tags", skill_path),
        allowed_tools=_as_string_list(
            metadata.get("allowed_tools", []),
            "allowed_tools",
            skill_path,
        ),
        metadata=metadata,
    )


def _split_front_matter(content: str) -> tuple[dict[str, Any], str]:
    normalized = content.lstrip("\ufeff")
    if not normalized.startswith("---\n"):
        return {}, normalized

    marker = "\n---\n"
    end = normalized.find(marker, len("---\n"))
    if end == -1:
        raise SkillParseError("Skill front matter is missing a closing marker")

    raw_meta = normalized[len("---\n") : end]
    body = normalized[end + len(marker) :]
    try:
        data = yaml.safe_load(raw_meta) or {}
    except yaml.YAMLError as exc:
        raise SkillParseError(f"Invalid skill front matter: {exc}") from exc
    if not isinstance(data, dict):
        raise SkillParseError("Skill front matter must be a mapping")
    return data, body


def _first_heading(body: str) -> str:
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            return stripped.lstrip("#").strip()
    return ""


def _as_string_list(value: Any, field_name: str, path: Path) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        return [value]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise SkillParseError(f"Skill {path}: '{field_name}' must be a string list")
    return value
