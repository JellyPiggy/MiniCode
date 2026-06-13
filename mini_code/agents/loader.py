from __future__ import annotations

from pathlib import Path

from mini_code.agents.models import AgentDefinition
from mini_code.agents.parser import AgentParseError, parse_agent_file

AGENT_FILE_NAME = "AGENT.md"


class AgentLoader:
    def __init__(self, work_dir: str, extra_roots: list[Path] | None = None) -> None:
        root = Path(work_dir)
        self.roots = [
            Path(__file__).parent / "builtins",
            Path.home() / ".mini_code" / "agents",
            root / ".mini_code" / "agents",
        ]
        if extra_roots:
            self.roots.extend(extra_roots)

    def discover(self) -> list[AgentDefinition]:
        found: dict[str, AgentDefinition] = {}
        for root in self.roots:
            if not root.exists() or not root.is_dir():
                continue
            for path in sorted(root.glob(f"*/{AGENT_FILE_NAME}")):
                try:
                    agent = parse_agent_file(path)
                except AgentParseError:
                    continue
                found[agent.name] = agent
        return list(found.values())

    def load(self, name: str) -> AgentDefinition | None:
        wanted = name.lower()
        for agent in self.discover():
            if agent.name.lower() == wanted:
                return agent
        return None

    def catalog_text(self) -> str:
        agents = self.discover()
        if not agents:
            return ""
        lines = [
            "## Available Subagents",
            "Use the Task tool to delegate focused work to a subagent.",
        ]
        lines.extend(agent.summary_line() for agent in agents)
        return "\n".join(lines)
