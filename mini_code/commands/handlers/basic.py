from __future__ import annotations

from mini_code.commands.registry import Command, CommandContext, CommandType
from mini_code.agents import AgentLoader
from mini_code.memory import MemoryManager, SessionManager
from mini_code.permissions import PermissionMode
from mini_code.skills import SkillExecutor, SkillLoader
from mini_code.teams import TeamManager, TeamMember
from mini_code.worktree import WorktreeError


def _format_aliases(command: Command) -> str:
    if not command.aliases:
        return command.name
    return command.name + ", " + ", ".join(f"/{alias}" for alias in command.aliases)


async def handle_help(ctx: CommandContext) -> None:
    registry = ctx.config["registry"]

    if ctx.args:
        command = registry.find(ctx.args.lower())
        if command is None:
            ctx.ui.add_system_message(f"Unknown command: {ctx.args}. Use /help.")
            return
        lines = [f"/{command.name}"]
        if command.aliases:
            lines[0] += f"  aliases: {', '.join('/' + a for a in command.aliases)}"
        lines.append(f"  {command.description}")
        if command.usage:
            lines.append(f"  Usage: {command.usage}")
        if command.arg_prompt:
            lines.append(f"  Arguments: {command.arg_prompt}")
        ctx.ui.add_system_message("\n".join(lines))
        return

    lines = ["Available commands:"]
    for command in registry.list_commands():
        aliases = f"/{_format_aliases(command)}"
        lines.append(f"  {aliases:<24} {command.description}")
    lines.append("")
    lines.append("Use /help <command> for details.")
    ctx.ui.add_system_message("\n".join(lines))


async def handle_clear(ctx: CommandContext) -> None:
    ctx.ui.clear_chat()
    ctx.ui.add_system_message("Cleared.")


async def handle_status(ctx: CommandContext) -> None:
    input_tokens, output_tokens = ctx.ui.get_token_count()
    mode = ctx.agent.permission_mode.value if ctx.agent else "unknown"
    ctx.ui.add_system_message(
        f"Mode: {mode}\nInput tokens: {input_tokens}\nOutput tokens: {output_tokens}"
    )


async def handle_permission(ctx: CommandContext) -> None:
    if ctx.agent is None:
        ctx.ui.add_system_message("No agent is active.")
        return
    if not ctx.args:
        ctx.ui.add_system_message(f"Permission mode: {ctx.agent.permission_mode.value}")
        return
    try:
        mode = PermissionMode(ctx.args)
    except ValueError:
        choices = ", ".join(item.value for item in PermissionMode)
        ctx.ui.add_system_message(f"Unknown permission mode. Choose one of: {choices}")
        return
    ctx.agent.set_permission_mode(mode)
    ctx.ui.set_plan_mode(mode == PermissionMode.PLAN)
    ctx.ui.refresh_status()
    ctx.ui.add_system_message(f"Permission mode set to {mode.value}.")


async def _placeholder(ctx: CommandContext) -> None:
    ctx.ui.add_system_message(
        f"/{ctx.config.get('command_name', 'command')} will be implemented in a later milestone."
    )


async def handle_mcp(ctx: CommandContext) -> None:
    manager = ctx.config.get("mcp_manager") if isinstance(ctx.config, dict) else None
    configured = []
    if isinstance(ctx.config, dict):
        configured = list(ctx.config.get("mcp_servers", []) or [])

    names = [getattr(server, "name", str(server)) for server in configured]
    clients = getattr(manager, "_clients", {}) if manager is not None else {}
    if not names and clients:
        names = list(clients.keys())

    if not names:
        ctx.ui.add_system_message("No MCP servers configured.")
        return

    lines = ["MCP servers:"]
    for name in names:
        client = clients.get(name) if isinstance(clients, dict) else None
        status = "connected" if getattr(client, "is_alive", False) else "configured"
        lines.append(f"  {name}: {status}")
    ctx.ui.add_system_message("\n".join(lines))


async def handle_skill(ctx: CommandContext) -> None:
    loader = None
    if isinstance(ctx.config, dict):
        loader = ctx.config.get("skill_loader")
    if loader is None:
        loader = SkillLoader(".")

    parts = ctx.args.split(None, 1)
    action = parts[0] if parts else "list"
    rest = parts[1].strip() if len(parts) > 1 else ""

    if action in ("list", "ls"):
        skills = loader.discover()
        if not skills:
            ctx.ui.add_system_message("No skills found.")
            return
        ctx.ui.add_system_message("Skills:\n" + "\n".join(skill.summary_line() for skill in skills))
        return

    if action in ("load", "use") and rest:
        if ctx.agent is None:
            ctx.ui.add_system_message("No agent is active.")
            return
        skill = loader.load(rest)
        if skill is None:
            ctx.ui.add_system_message(f"Skill not found: {rest}")
            return
        SkillExecutor(ctx.agent).activate(skill)
        if hasattr(ctx.agent, "set_skill_catalog"):
            ctx.agent.set_skill_catalog(loader.catalog_text())
        ctx.ui.add_system_message(f"Loaded skill: {skill.name}")
        return

    if action == "clear":
        if ctx.agent is None:
            ctx.ui.add_system_message("No agent is active.")
            return
        SkillExecutor(ctx.agent).clear()
        ctx.ui.add_system_message("Skills cleared.")
        return

    ctx.ui.add_system_message("Usage: /skill [list|load <name>|clear]")


async def handle_agents(ctx: CommandContext) -> None:
    loader = None
    if isinstance(ctx.config, dict):
        loader = ctx.config.get("agent_loader")
    if loader is None:
        loader = AgentLoader(".")
    agents = loader.discover()
    if not agents:
        ctx.ui.add_system_message("No subagents found.")
        return
    ctx.ui.add_system_message(
        "Subagents:\n" + "\n".join(agent.summary_line() for agent in agents)
    )


async def handle_tasks(ctx: CommandContext) -> None:
    manager = ctx.config.get("task_manager") if isinstance(ctx.config, dict) else None
    if manager is None:
        ctx.ui.add_system_message("No task manager is active.")
        return
    tasks = manager.list()
    if not tasks:
        ctx.ui.add_system_message("No tasks yet.")
        return
    lines = ["Tasks:"]
    for task in tasks[-10:]:
        lines.append(f"  {task.id}  {task.status.value}  {task.agent_name}")
    ctx.ui.add_system_message("\n".join(lines))


async def handle_trace(ctx: CommandContext) -> None:
    manager = ctx.config.get("trace_manager") if isinstance(ctx.config, dict) else None
    if manager is None:
        ctx.ui.add_system_message("No trace manager is active.")
        return
    events = manager.read_recent(10)
    if not events:
        ctx.ui.add_system_message("No trace events yet.")
        return
    lines = ["Trace:"]
    for event in events:
        target = f" {event.task_id}" if event.task_id else ""
        lines.append(f"  {event.kind}{target}: {event.message}")
    ctx.ui.add_system_message("\n".join(lines))


async def handle_worktree(ctx: CommandContext) -> None:
    manager = ctx.config.get("worktree_manager") if isinstance(ctx.config, dict) else None
    if manager is None:
        ctx.ui.add_system_message("No worktree manager is active.")
        return

    parts = ctx.args.split(None, 1)
    action = parts[0] if parts else "list"
    rest = parts[1].strip() if len(parts) > 1 else ""

    if action == "list":
        records = manager.list()
        if not records:
            ctx.ui.add_system_message("No Mini Code worktrees yet.")
            return
        lines = ["Worktrees:"]
        for record in records:
            lines.append(f"  {record.name}  {record.branch}  {record.path}")
        ctx.ui.add_system_message("\n".join(lines))
        return

    if action == "current":
        record = manager.current()
        if record is None:
            ctx.ui.add_system_message("Not inside a Mini Code worktree.")
            return
        ctx.ui.add_system_message(f"Current worktree: {record.name}\n{record.path}")
        return

    if action == "create" and rest:
        try:
            record = manager.create(rest)
        except WorktreeError as exc:
            ctx.ui.add_system_message(f"Worktree error: {exc}")
            return
        ctx.ui.add_system_message(f"Created worktree: {record.name}\n{record.path}")
        return

    if action == "cleanup":
        removed = manager.cleanup_stale()
        ctx.ui.add_system_message(f"Removed {len(removed)} stale worktree(s).")
        return

    ctx.ui.add_system_message("Usage: /worktree [list|current|create <name>|cleanup]")


async def handle_team(ctx: CommandContext) -> None:
    manager = ctx.config.get("team_manager") if isinstance(ctx.config, dict) else None
    if manager is None:
        manager = TeamManager()

    parts = ctx.args.split(None, 2)
    action = parts[0] if parts else "list"

    if action == "list":
        teams = manager.list()
        if not teams:
            ctx.ui.add_system_message("No teams yet.")
            return
        ctx.ui.add_system_message("Teams:\n" + "\n".join(team.summary_line() for team in teams))
        return

    if action == "create" and len(parts) >= 2:
        name = parts[1]
        member_names = [item.strip() for item in (parts[2] if len(parts) > 2 else "").split(",") if item.strip()]
        members = [TeamMember(member_name) for member_name in member_names]
        team = manager.create(name, members)
        ctx.ui.add_system_message(f"Created team {team.name} with {len(team.members)} member(s).")
        return

    if action == "delete" and len(parts) >= 2:
        ctx.ui.add_system_message("Team deleted." if manager.delete(parts[1]) else "Team not found.")
        return

    if action == "send" and len(parts) >= 3:
        target = parts[1]
        if "/" not in target:
            ctx.ui.add_system_message("Usage: /team send <team>/<recipient> <message>")
            return
        team_name, recipient = target.split("/", 1)
        try:
            message = manager.send_message(team_name, "user", recipient, parts[2])
        except ValueError as exc:
            ctx.ui.add_system_message(str(exc))
            return
        ctx.ui.add_system_message(f"Sent {message.id}.")
        return

    if action == "messages":
        team_name = parts[1] if len(parts) >= 2 else None
        messages = manager.mailbox.list(team_name=team_name)
        if not messages:
            ctx.ui.add_system_message("No team messages yet.")
            return
        lines = ["Team messages:"]
        for message in messages[-10:]:
            lines.append(f"  {message.id} {message.team_name}: {message.sender} -> {message.recipient}: {message.content}")
        ctx.ui.add_system_message("\n".join(lines))
        return

    ctx.ui.add_system_message("Usage: /team [list|create <name> [members]|delete <name>|send <team>/<recipient> <message>|messages [team]]")


async def handle_compact(ctx: CommandContext) -> None:
    if ctx.agent is None or ctx.conversation is None:
        ctx.ui.add_system_message("No active conversation to compact.")
        return
    result = await ctx.agent.manual_compact(ctx.conversation)
    before_tokens = getattr(result, "before_tokens", None)
    if before_tokens is not None:
        ctx.ui.add_system_message(f"Context compacted from {before_tokens} tokens.")
    else:
        ctx.ui.add_system_message(getattr(result, "message", str(result)))


async def handle_session(ctx: CommandContext) -> None:
    manager = ctx.session_manager
    if manager is None:
        manager = SessionManager(".")

    parts = ctx.args.split()
    action = parts[0] if parts else "list"
    if action == "list":
        metas = manager.list()
        if not metas:
            ctx.ui.add_system_message("No sessions yet.")
            return
        lines = ["Sessions:"]
        for meta in metas[:10]:
            title = meta.title or "(untitled)"
            lines.append(f"  {meta.id}  {title}")
        ctx.ui.add_system_message("\n".join(lines))
    elif action == "delete" and len(parts) > 1:
        ctx.ui.add_system_message("Session deleted." if manager.delete(parts[1]) else "Session not found.")
    else:
        ctx.ui.add_system_message("Usage: /session [list|delete <id>]")


async def handle_memory(ctx: CommandContext) -> None:
    manager = ctx.memory_manager
    if manager is None:
        manager = MemoryManager(".")

    parts = ctx.args.split(None, 1)
    action = parts[0] if parts else "show"
    rest = parts[1] if len(parts) > 1 else ""

    if action in ("show", "list"):
        ctx.ui.add_system_message(manager.get_display_text())
    elif action == "clear":
        manager.clear()
        ctx.ui.add_system_message("Memory cleared.")
    elif action == "add" and rest:
        manager.remember(rest)
        ctx.ui.add_system_message("Memory saved.")
    else:
        ctx.ui.add_system_message("Usage: /memory [show|add <text>|clear]")


HELP_COMMAND = Command(
    name="help",
    aliases=["h", "?"],
    description="Show command help",
    usage="/help [command]",
    type=CommandType.LOCAL,
    handler=handle_help,
)

CLEAR_COMMAND = Command(
    name="clear",
    aliases=["cls"],
    description="Clear the chat view",
    usage="/clear",
    type=CommandType.LOCAL_UI,
    handler=handle_clear,
)

STATUS_COMMAND = Command(
    name="status",
    aliases=["s"],
    description="Show current status",
    usage="/status",
    type=CommandType.LOCAL,
    handler=handle_status,
)

PERMISSION_COMMAND = Command(
    name="permission",
    aliases=["perm"],
    description="Show or change permission mode",
    usage="/permission [mode]",
    arg_prompt="default | acceptEdits | plan | bypassPermissions | custom | dontAsk",
    type=CommandType.LOCAL,
    handler=handle_permission,
)

COMPACT_COMMAND = Command(
    name="compact",
    description="Compact conversation context",
    usage="/compact",
    type=CommandType.LOCAL,
    handler=handle_compact,
)

SESSION_COMMAND = Command(
    name="session",
    description="Manage sessions",
    usage="/session [list|delete <id>]",
    type=CommandType.LOCAL,
    handler=handle_session,
)

MEMORY_COMMAND = Command(
    name="memory",
    description="Manage memory",
    usage="/memory [show|add <text>|clear]",
    type=CommandType.LOCAL,
    handler=handle_memory,
)

SKILL_COMMAND = Command(
    name="skill",
    aliases=["skills"],
    description="List or load skills",
    usage="/skill [list|load <name>|clear]",
    type=CommandType.LOCAL,
    handler=handle_skill,
)

AGENTS_COMMAND = Command(
    name="agents",
    description="List available subagents",
    usage="/agents",
    type=CommandType.LOCAL,
    handler=handle_agents,
)

TASKS_COMMAND = Command(
    name="tasks",
    description="Show delegated tasks",
    usage="/tasks",
    type=CommandType.LOCAL,
    handler=handle_tasks,
)

TRACE_COMMAND = Command(
    name="trace",
    description="Show recent task trace events",
    usage="/trace",
    type=CommandType.LOCAL,
    handler=handle_trace,
)

WORKTREE_COMMAND = Command(
    name="worktree",
    aliases=["wt"],
    description="Manage Mini Code git worktrees",
    usage="/worktree [list|current|create <name>|cleanup]",
    type=CommandType.LOCAL,
    handler=handle_worktree,
)

TEAM_COMMAND = Command(
    name="team",
    aliases=["teams"],
    description="Manage in-process Mini Code teams",
    usage="/team [list|create|delete|send|messages]",
    type=CommandType.LOCAL,
    handler=handle_team,
)

MCP_COMMAND = Command(
    name="mcp",
    description="Show MCP server status",
    usage="/mcp",
    type=CommandType.LOCAL,
    handler=handle_mcp,
)
