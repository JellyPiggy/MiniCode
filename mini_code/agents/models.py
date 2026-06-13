from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class AgentDefinition:
    name: str
    description: str
    prompt: str
    path: Path
    tools: list[str] = field(default_factory=list)

    def summary_line(self) -> str:
        return f"- {self.name}: {self.description or 'No description'}"
