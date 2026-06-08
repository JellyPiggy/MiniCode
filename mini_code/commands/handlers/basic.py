from __future__ import annotations

from mini_code.commands.registry import Command, CommandContext, CommandType
from mini_code.memory import MemoryManager, SessionManager
from mini_code.permissions import PermissionMode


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

MCP_COMMAND = Command(
    name="mcp",
    description="Show MCP server status",
    usage="/mcp",
    type=CommandType.LOCAL,
    handler=handle_mcp,
)
