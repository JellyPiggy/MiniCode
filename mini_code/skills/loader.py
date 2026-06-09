from __future__ import annotations

from pathlib import Path

from mini_code.skills.parser import Skill, SkillParseError, parse_skill_file

SKILL_FILE_NAME = "SKILL.md"


class SkillLoader:
    def __init__(
        self,
        work_dir: str,
        extra_roots: list[Path] | None = None,
    ) -> None:
        root = Path(work_dir)
        self.roots = [
            Path(__file__).parent / "builtins",
            Path.home() / ".mini_code" / "skills",
            root / ".mini_code" / "skills",
        ]
        if extra_roots:
            self.roots.extend(extra_roots)

    def discover(self) -> list[Skill]:
        found: dict[str, Skill] = {}
        for root in self.roots:
            if not root.exists() or not root.is_dir():
                continue
            for path in sorted(root.glob(f"*/{SKILL_FILE_NAME}")):
                try:
                    skill = parse_skill_file(path)
                except SkillParseError:
                    continue
                found[skill.name] = skill
        return list(found.values())

    def load(self, name: str) -> Skill | None:
        wanted = name.lower()
        for skill in self.discover():
            if skill.name.lower() == wanted:
                return skill
        return None

    def catalog_text(self) -> str:
        skills = self.discover()
        if not skills:
            return ""
        lines = [
            "## Available Skills",
            "Use `/skill <name>` to activate a skill when it matches the task.",
        ]
        lines.extend(skill.summary_line() for skill in skills)
        return "\n".join(lines)
