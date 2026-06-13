from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from mini_code.agents.models import AgentDefinition


class AgentParseError(Exception):
    pass


def parse_agent_file(path: Path) -> AgentDefinition:
    if not path.exists() or not path.is_file():
        raise AgentParseError(f"Agent file not found: {path}")
    return parse_agent_markdown(path.read_text(encoding="utf-8"), path)


def parse_agent_markdown(content: str, path: Path | None = None) -> AgentDefinition:
    agent_path = path or Path("AGENT.md")
    metadata, body = _split_front_matter(content)
    name = str(metadata.get("name") or agent_path.parent.name).strip()
    description = str(metadata.get("description") or _first_heading(body) or "").strip()
    if not name:
        raise AgentParseError(f"Agent at {agent_path} is missing a name")
    tools = _as_string_list(metadata.get("tools", []), "tools", agent_path)
    return AgentDefinition(
        name=name,
        description=description,
        prompt=body.strip(),
        path=agent_path,
        tools=tools,
    )


def _split_front_matter(content: str) -> tuple[dict[str, Any], str]:
    normalized = content.lstrip("\ufeff")
    if not normalized.startswith("---\n"):
        return {}, normalized
    marker = "\n---\n"
    end = normalized.find(marker, len("---\n"))
    if end == -1:
        raise AgentParseError("Agent front matter is missing a closing marker")
    raw_meta = normalized[len("---\n") : end]
    body = normalized[end + len(marker) :]
    try:
        data = yaml.safe_load(raw_meta) or {}
    except yaml.YAMLError as exc:
        raise AgentParseError(f"Invalid agent front matter: {exc}") from exc
    if not isinstance(data, dict):
        raise AgentParseError("Agent front matter must be a mapping")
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
        raise AgentParseError(f"Agent {path}: '{field_name}' must be a string list")
    return value
