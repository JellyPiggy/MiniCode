from __future__ import annotations

from pathlib import Path

import pytest

from mini_code.skills import (
    SkillExecutor,
    SkillLoader,
    SkillParseError,
    parse_skill_markdown,
    render_skill_prompt,
)


def test_parse_skill_markdown_with_front_matter(tmp_path: Path) -> None:
    path = tmp_path / "skills" / "review" / "SKILL.md"
    skill = parse_skill_markdown(
        """---
name: reviewer
description: Review code
tags: ["quality"]
allowed_tools: ["ReadFile"]
---

# Body

Check the diff.
""",
        path,
    )

    assert skill.name == "reviewer"
    assert skill.description == "Review code"
    assert skill.tags == ["quality"]
    assert skill.allowed_tools == ["ReadFile"]
    assert "Check the diff" in skill.body


def test_parse_skill_uses_directory_name_without_front_matter(tmp_path: Path) -> None:
    path = tmp_path / "skills" / "docs" / "SKILL.md"
    skill = parse_skill_markdown("# Docs\n\nWrite docs.", path)

    assert skill.name == "docs"
    assert skill.description == "Docs"


def test_parse_skill_rejects_invalid_front_matter() -> None:
    with pytest.raises(SkillParseError):
        parse_skill_markdown("---\nname: [bad\n---\nbody")


def test_skill_loader_discovers_project_and_builtin_skills(tmp_path: Path) -> None:
    skill_dir = tmp_path / ".mini_code" / "skills" / "docs"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: docs\ndescription: Write docs\n---\nDocument changes.",
        encoding="utf-8",
    )

    loader = SkillLoader(str(tmp_path))
    names = {skill.name for skill in loader.discover()}

    assert "docs" in names
    assert "review" in names
    assert "docs: Write docs" in loader.catalog_text()


def test_skill_executor_activates_rendered_prompt(tmp_path: Path) -> None:
    class FakeAgent:
        def __init__(self) -> None:
            self.active_skills = {}

        def activate_skill(self, name: str, prompt: str) -> None:
            self.active_skills[name] = prompt

        def clear_active_skills(self) -> None:
            self.active_skills.clear()

    skill = parse_skill_markdown(
        "---\nname: docs\ndescription: Write docs\nallowed_tools: [ReadFile]\n---\nBody",
        tmp_path / "SKILL.md",
    )
    agent = FakeAgent()

    SkillExecutor(agent).activate(skill)

    assert "docs" in agent.active_skills
    assert "Allowed tools: ReadFile" in render_skill_prompt(skill)

    SkillExecutor(agent).clear()
    assert agent.active_skills == {}
