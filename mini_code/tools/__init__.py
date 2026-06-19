from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mini_code.tools.base import Tool

if TYPE_CHECKING:
    from mini_code.cache import FileCache


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._disabled: set[str] = set()
        self._discovered: set[str] = set()

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def is_enabled(self, name: str) -> bool:
        return name in self._tools and name not in self._disabled

    def enable(self, name: str) -> None:
        self._disabled.discard(name)

    def disable(self, name: str) -> None:
        if name in self._tools:
            self._disabled.add(name)

    def enable_all(self) -> None:
        self._disabled.clear()

    def mark_discovered(self, name: str) -> None:
        self._discovered.add(name)

    def is_discovered(self, name: str) -> bool:
        return name in self._discovered

    def get_deferred_tool_names(self) -> list[str]:
        return [
            name
            for name, tool in self._tools.items()
            if tool.should_defer
            and name not in self._discovered
            and name not in self._disabled
        ]

    def search_deferred(
        self,
        query: str,
        max_results: int,
        protocol: str = "anthropic",
    ) -> list[dict[str, Any]]:
        query_lower = query.lower()
        scored: list[tuple[int, str, Tool]] = []
        for name, tool in self._tools.items():
            if not tool.should_defer or name in self._disabled:
                continue
            score = 0
            name_lower = name.lower()
            description_lower = (tool.description or "").lower()
            if query_lower in name_lower:
                score += 10
            if query_lower in description_lower:
                score += 5
            for word in query_lower.split():
                if word in name_lower:
                    score += 3
                if word in description_lower:
                    score += 1
            if score > 0:
                scored.append((score, name, tool))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            _schema_for_protocol(tool, protocol)
            for _, _, tool in scored[:max_results]
        ]

    def find_deferred_by_names(
        self,
        names: list[str],
        protocol: str = "anthropic",
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for name in names:
            tool = self._tools.get(name)
            if tool is None or not tool.should_defer:
                continue
            results.append(_schema_for_protocol(tool, protocol))
        return results

    def list_tools(self) -> list[Tool]:
        return list(self._tools.values())

    def get_all_schemas(self, protocol: str = "anthropic") -> list[dict[str, Any]]:
        schemas: list[dict[str, Any]] = []
        for name, tool in self._tools.items():
            if name in self._disabled:
                continue
            if tool.should_defer and name not in self._discovered:
                continue
            schemas.append(_schema_for_protocol(tool, protocol))
        return schemas


def _schema_for_protocol(tool: Tool, protocol: str) -> dict[str, Any]:
    schema = tool.get_schema()
    if protocol in ("openai", "openai-compat"):
        return {
            "type": "function",
            "name": schema["name"],
            "description": schema["description"],
            "parameters": schema["input_schema"],
        }
    return schema


def create_default_registry(
    file_cache: FileCache | None = None,
    file_history: Any = None,
    agent_loader: Any = None,
    task_manager: Any = None,
    team_manager: Any = None,
    work_dir: str = ".",
) -> ToolRegistry:
    from mini_code.tools.bash import Bash
    from mini_code.tools.edit_file import EditFile
    from mini_code.tools.file_state_cache import FileStateCache
    from mini_code.tools.glob import Glob
    from mini_code.tools.grep import Grep
    from mini_code.tools.read_file import ReadFile
    from mini_code.tools.task import Task
    from mini_code.tools.team import SendMessage, TeamCreate, TeamDelete
    from mini_code.tools.write_file import WriteFile
    from mini_code.teams import TeamManager

    file_state_cache = FileStateCache()
    registry = ToolRegistry()
    registry.register(
        ReadFile(file_cache=file_cache, file_state_cache=file_state_cache)
    )
    registry.register(
        WriteFile(
            file_cache=file_cache,
            file_history=file_history,
            file_state_cache=file_state_cache,
        )
    )
    registry.register(
        EditFile(
            file_cache=file_cache,
            file_history=file_history,
            file_state_cache=file_state_cache,
        )
    )
    registry.register(Bash())
    registry.register(Glob())
    registry.register(Grep())
    registry.register(
        Task(
            agent_loader=agent_loader,
            task_manager=task_manager,
            work_dir=work_dir,
        )
    )
    team_manager = team_manager or TeamManager()
    registry.register(TeamCreate(team_manager))
    registry.register(TeamDelete(team_manager))
    registry.register(SendMessage(team_manager))
    return registry
