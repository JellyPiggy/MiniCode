from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class TeamMember:
    name: str
    role: str = "assistant"
    description: str = ""


@dataclass
class Team:
    name: str
    members: list[TeamMember] = field(default_factory=list)

    def has_member(self, name: str) -> bool:
        return any(member.name == name for member in self.members)

    def summary_line(self) -> str:
        names = ", ".join(member.name for member in self.members) or "no members"
        return f"- {self.name}: {names}"
