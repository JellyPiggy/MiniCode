from __future__ import annotations

from mini_code.skills.parser import Skill


def render_skill_prompt(skill: Skill) -> str:
    lines = [
        f"Description: {skill.description or 'No description'}",
    ]
    if skill.allowed_tools:
        lines.append("Allowed tools: " + ", ".join(skill.allowed_tools))
    if skill.tags:
        lines.append("Tags: " + ", ".join(skill.tags))
    lines.extend(["", skill.body])
    return "\n".join(lines).strip()


class SkillExecutor:
    def __init__(self, agent) -> None:
        self.agent = agent

    def activate(self, skill: Skill) -> None:
        self.agent.activate_skill(skill.name, render_skill_prompt(skill))

    def clear(self) -> None:
        self.agent.clear_active_skills()
