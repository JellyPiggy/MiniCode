from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from mini_code.commands.parser import complete, parse_command
from mini_code.commands.registry import (
    Command,
    CommandContext,
    CommandRegistry,
    CommandType,
)
from mini_code.commands.handlers import register_all_commands
from mini_code.commands.handlers.basic import handle_help, handle_mcp, handle_permission, handle_status
from mini_code.commands.handlers.basic import (
    handle_agents,
    handle_compact,
    handle_memory,
    handle_session,
    handle_skill,
    handle_tasks,
    handle_team,
    handle_trace,
    handle_worktree,
)
from mini_code.conversation import ConversationManager
from mini_code.memory import MemoryManager, SessionManager
from mini_code.permissions import PermissionMode


def _make_command(
    name: str,
    aliases: list[str] | None = None,
    hidden: bool = False,
    handler=None,
) -> Command:
    return Command(
        name=name,
        aliases=aliases or [],
        description=f"Test {name}",
        type=CommandType.LOCAL,
        handler=handler or AsyncMock(),
        hidden=hidden,
    )


class MockUI:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.sent_messages: list[str] = []
        self.plan_mode = False
        self.cleared = False
        self.refreshed = False

    def add_system_message(self, text: str) -> None:
        self.messages.append(text)

    def send_user_message(self, text: str) -> None:
        self.sent_messages.append(text)

    def set_plan_mode(self, enabled: bool) -> None:
        self.plan_mode = enabled

    def get_token_count(self) -> tuple[int, int]:
        return 100, 25

    def refresh_status(self) -> None:
        self.refreshed = True

    def clear_chat(self) -> None:
        self.cleared = True


class MockAgent:
    def __init__(self) -> None:
        self.permission_mode = PermissionMode.DEFAULT
        self.active_skills: dict[str, str] = {}
        self.skill_catalog = ""

    def set_permission_mode(self, mode: PermissionMode) -> None:
        self.permission_mode = mode

    def activate_skill(self, name: str, prompt_body: str) -> None:
        self.active_skills[name] = prompt_body

    def clear_active_skills(self) -> None:
        self.active_skills.clear()

    def set_skill_catalog(self, catalog: str) -> None:
        self.skill_catalog = catalog


def make_context(
    args: str = "",
    ui: MockUI | None = None,
    agent=None,
) -> CommandContext:
    return CommandContext(
        args=args,
        agent=agent,
        conversation=None,
        session=None,
        session_manager=None,
        memory_manager=None,
        ui=ui or MockUI(),
        config={},
    )


def test_parse_command_variants() -> None:
    assert parse_command("/help") == ("help", "", True)
    assert parse_command("/HELP topic") == ("help", "topic", True)
    assert parse_command("/") == ("", "", True)
    assert parse_command("hello") == ("", "", False)
    assert parse_command("   ") == ("", "", False)


def test_registry_register_find_and_conflicts() -> None:
    registry = CommandRegistry()
    command = _make_command("help", aliases=["h"])
    registry.register_sync(command)

    assert registry.find("help") is command
    assert registry.find("h") is command
    with pytest.raises(ValueError, match="conflicts"):
        registry.register_sync(_make_command("h"))


def test_list_commands_excludes_hidden() -> None:
    registry = CommandRegistry()
    registry.register_sync(_make_command("visible"))
    registry.register_sync(_make_command("hidden", hidden=True))

    assert [command.name for command in registry.list_commands()] == ["visible"]


def test_complete_matches_names_and_aliases() -> None:
    registry = CommandRegistry()
    registry.register_sync(_make_command("help", aliases=["h"]))
    registry.register_sync(_make_command("status", aliases=["s"]))
    registry.register_sync(_make_command("session"))
    registry.register_sync(_make_command("secret", hidden=True))

    values = [value for _, value in complete(registry, "/s")]

    assert "/status" in values
    assert "/session" in values
    assert "/secret" not in values


def test_register_all_commands() -> None:
    registry = CommandRegistry()
    register_all_commands(registry)
    names = {command.name for command in registry.list_commands()}

    assert {"help", "clear", "status", "permission"}.issubset(names)


def test_help_handler_lists_commands() -> None:
    registry = CommandRegistry()
    register_all_commands(registry)
    ui = MockUI()
    ctx = make_context(ui=ui)
    ctx.config = {"registry": registry}

    asyncio.run(handle_help(ctx))

    assert "Available commands" in ui.messages[0]
    assert "/help" in ui.messages[0]


def test_help_handler_shows_single_command() -> None:
    registry = CommandRegistry()
    register_all_commands(registry)
    ui = MockUI()
    ctx = make_context(args="permission", ui=ui)
    ctx.config = {"registry": registry}

    asyncio.run(handle_help(ctx))

    assert "/permission" in ui.messages[0]
    assert "Usage:" in ui.messages[0]


def test_status_handler_uses_token_counts() -> None:
    ui = MockUI()
    agent = MockAgent()
    ctx = make_context(ui=ui, agent=agent)

    asyncio.run(handle_status(ctx))

    assert "Input tokens: 100" in ui.messages[0]
    assert "Output tokens: 25" in ui.messages[0]


def test_permission_handler_sets_mode() -> None:
    ui = MockUI()
    agent = MockAgent()
    ctx = make_context(args="plan", ui=ui, agent=agent)

    asyncio.run(handle_permission(ctx))

    assert agent.permission_mode == PermissionMode.PLAN
    assert ui.plan_mode is True
    assert ui.refreshed is True
    assert "plan" in ui.messages[0]


def test_permission_handler_reports_invalid_mode() -> None:
    ui = MockUI()
    agent = MockAgent()
    ctx = make_context(args="bad", ui=ui, agent=agent)

    asyncio.run(handle_permission(ctx))

    assert "Unknown permission mode" in ui.messages[0]


def test_session_handler_lists_sessions(tmp_path) -> None:
    manager = SessionManager(str(tmp_path))
    session = manager.create()
    session.close()
    ui = MockUI()
    ctx = make_context(ui=ui)
    ctx.session_manager = manager

    asyncio.run(handle_session(ctx))

    assert "Sessions:" in ui.messages[0]
    assert session.session_id in ui.messages[0]


def test_memory_handler_add_show_clear(tmp_path, monkeypatch) -> None:
    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    manager = MemoryManager(str(project))
    ui = MockUI()
    ctx = make_context(args="add remember this", ui=ui)
    ctx.memory_manager = manager

    asyncio.run(handle_memory(ctx))
    assert "Memory saved" in ui.messages[0]

    ui.messages.clear()
    ctx.args = "show"
    asyncio.run(handle_memory(ctx))
    assert "remember this" in ui.messages[0]

    ui.messages.clear()
    ctx.args = "clear"
    asyncio.run(handle_memory(ctx))
    assert "Memory cleared" in ui.messages[0]


def test_compact_handler_reports_result() -> None:
    class FakeAgent:
        async def manual_compact(self, conversation):
            return type("Compact", (), {"before_tokens": 123})()

    ui = MockUI()
    ctx = make_context(ui=ui, agent=FakeAgent())
    ctx.conversation = ConversationManager()

    asyncio.run(handle_compact(ctx))

    assert "123" in ui.messages[0]


def test_mcp_handler_reports_configured_servers() -> None:
    ui = MockUI()
    ctx = make_context(ui=ui)
    ctx.config = {
        "mcp_servers": [type("Server", (), {"name": "docs"})()],
        "mcp_manager": type("Manager", (), {"_clients": {}})(),
    }

    asyncio.run(handle_mcp(ctx))

    assert "docs: configured" in ui.messages[0]


def test_skill_handler_loads_skill(tmp_path: Path) -> None:
    skill_dir = tmp_path / ".mini_code" / "skills" / "docs"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: docs\ndescription: Write docs\n---\nDocument changes.",
        encoding="utf-8",
    )
    from mini_code.skills import SkillLoader

    agent = MockAgent()
    ui = MockUI()
    ctx = make_context(args="load docs", ui=ui, agent=agent)
    ctx.config = {"skill_loader": SkillLoader(str(tmp_path))}

    asyncio.run(handle_skill(ctx))

    assert "Loaded skill: docs" in ui.messages[0]
    assert "Document changes" in agent.active_skills["docs"]


def test_agents_handler_lists_subagents(tmp_path: Path) -> None:
    agent_dir = tmp_path / ".mini_code" / "agents" / "docs"
    agent_dir.mkdir(parents=True)
    (agent_dir / "AGENT.md").write_text(
        "---\nname: docs\ndescription: Write docs\n---\nBody",
        encoding="utf-8",
    )
    from mini_code.agents import AgentLoader

    ui = MockUI()
    ctx = make_context(ui=ui)
    ctx.config = {"agent_loader": AgentLoader(str(tmp_path))}

    asyncio.run(handle_agents(ctx))

    assert "docs: Write docs" in ui.messages[0]


def test_tasks_and_trace_handlers_report_state(tmp_path: Path) -> None:
    from mini_code.agents import parse_agent_markdown
    from mini_code.tasks import TaskManager
    from mini_code.trace import TraceManager

    trace = TraceManager(str(tmp_path))
    manager = TaskManager(trace)
    agent = parse_agent_markdown("---\nname: docs\n---\nBody")
    asyncio.run(manager.run(agent, "do work"))
    ui = MockUI()
    ctx = make_context(ui=ui)
    ctx.config = {"task_manager": manager, "trace_manager": trace}

    asyncio.run(handle_tasks(ctx))
    asyncio.run(handle_trace(ctx))

    assert "task-0001" in ui.messages[0]
    assert "task_succeeded" in ui.messages[1]


def test_worktree_handler_lists_records(tmp_path: Path) -> None:
    from mini_code.worktree.manager import WorktreeRecord

    class FakeWorktreeManager:
        def list(self):
            return [
                WorktreeRecord(
                    name="fix",
                    branch="mini-code/fix",
                    path=str(tmp_path / "fix"),
                    base_ref="HEAD",
                )
            ]

    ui = MockUI()
    ctx = make_context(ui=ui)
    ctx.config = {"worktree_manager": FakeWorktreeManager()}

    asyncio.run(handle_worktree(ctx))

    assert "mini-code/fix" in ui.messages[0]


def test_team_handler_create_send_and_list_messages() -> None:
    from mini_code.teams import TeamManager

    manager = TeamManager()
    ui = MockUI()
    ctx = make_context(args="create core reviewer,implementer", ui=ui)
    ctx.config = {"team_manager": manager}

    asyncio.run(handle_team(ctx))
    ctx.args = "send core/reviewer please check"
    asyncio.run(handle_team(ctx))
    ctx.args = "messages core"
    asyncio.run(handle_team(ctx))

    assert "Created team core" in ui.messages[0]
    assert "Sent msg-0001" in ui.messages[1]
    assert "please check" in ui.messages[2]
