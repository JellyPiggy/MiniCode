from __future__ import annotations

from mini_code.commands.handlers.basic import (
    AGENTS_COMMAND,
    CLEAR_COMMAND,
    COMPACT_COMMAND,
    HELP_COMMAND,
    MEMORY_COMMAND,
    MCP_COMMAND,
    PERMISSION_COMMAND,
    SESSION_COMMAND,
    SKILL_COMMAND,
    STATUS_COMMAND,
    TEAM_COMMAND,
    TASKS_COMMAND,
    TRACE_COMMAND,
    WORKTREE_COMMAND,
)
from mini_code.commands.registry import CommandRegistry

ALL_COMMANDS = [
    HELP_COMMAND,
    CLEAR_COMMAND,
    STATUS_COMMAND,
    PERMISSION_COMMAND,
    COMPACT_COMMAND,
    SESSION_COMMAND,
    MEMORY_COMMAND,
    SKILL_COMMAND,
    AGENTS_COMMAND,
    TASKS_COMMAND,
    TRACE_COMMAND,
    WORKTREE_COMMAND,
    TEAM_COMMAND,
    MCP_COMMAND,
]


def register_all_commands(registry: CommandRegistry) -> None:
    for command in ALL_COMMANDS:
        registry.register_sync(command)
