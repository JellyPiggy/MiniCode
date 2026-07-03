from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

try:
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Horizontal, Vertical, VerticalScroll
    from textual.message import Message as TextualMessage
    from textual.widgets import Markdown, Static, TextArea
except ImportError as exc:  # pragma: no cover
    raise RuntimeError("Textual is required for the Mini Code interactive UI.") from exc

from mini_code.agent import (
    Agent,
    ErrorEvent,
    LoopComplete,
    PermissionRequest,
    PermissionResponse,
    StreamText,
    ThinkingText,
    ToolResultEvent,
    ToolUseEvent,
    TurnComplete,
    UsageEvent,
)
from mini_code.agents import AgentLoader
from mini_code.cache import FileCache
from mini_code.client import create_client, resolve_context_window
from mini_code.commands import CommandContext, CommandRegistry, parse_command
from mini_code.commands.handlers import register_all_commands
from mini_code.config import MCPServerConfig, ProviderConfig
from mini_code.conversation import ConversationManager
from mini_code.filehistory import FileHistory
from mini_code.hooks import HookEngine, load_hooks
from mini_code.instructions import load_instructions
from mini_code.memory import MemoryManager, Session, SessionManager
from mini_code.mcp import MCPManager
from mini_code.permission_dialog import InlinePermissionWidget
from mini_code.permissions import (
    DangerousCommandDetector,
    PathSandbox,
    PermissionChecker,
    PermissionMode,
    RuleEngine,
)
from mini_code.skills import SkillLoader
from mini_code.tasks import TaskManager
from mini_code.teams import TeamManager
from mini_code.tools import create_default_registry
from mini_code.trace import TraceManager
from mini_code.worktree import WorktreeManager

MAX_AT_REF_BYTES = 10_240
_SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".mini_code", "build"}


def scan_files_for_at(prefix: str, work_dir: str, limit: int = 10) -> list[str]:
    matches: list[str] = []
    base = os.path.join(work_dir, os.path.dirname(prefix)) if "/" in prefix else work_dir
    name_prefix = os.path.basename(prefix).lower()
    if not os.path.isdir(base):
        return matches
    try:
        for entry in sorted(os.listdir(base)):
            if entry in _SKIP_DIRS or entry.startswith("."):
                continue
            if entry.lower().startswith(name_prefix):
                relative = os.path.join(os.path.dirname(prefix), entry) if "/" in prefix else entry
                if os.path.isdir(os.path.join(base, entry)):
                    relative += "/"
                matches.append(relative)
                if len(matches) >= limit:
                    break
    except OSError:
        pass
    return matches


class ChatInput(TextArea):
    BINDINGS = [
        Binding("enter", "submit", "Submit", priority=True),
        Binding("shift+enter", "newline", "Newline", priority=True),
        Binding("ctrl+j", "newline", "Newline", priority=True),
        Binding("up", "history_up", "History up", priority=True),
        Binding("down", "history_down", "History down", priority=True),
    ]

    class Submitted(TextualMessage):
        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.cursor_blink = False
        self._history: list[str] = []
        self._history_index = -1
        self._history_draft = ""
        self._history_file: Path | None = None

    def load_history(self, work_dir: str) -> None:
        self._history_file = Path(work_dir) / ".mini_code" / "history"
        if self._history_file.exists():
            try:
                self._history = [
                    line
                    for line in self._history_file.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
            except OSError:
                pass

    def _persist_entry(self, text: str) -> None:
        if self._history_file is None:
            return
        try:
            self._history_file.parent.mkdir(parents=True, exist_ok=True)
            with self._history_file.open("a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError:
            pass

    def action_submit(self) -> None:
        text = self.text.strip()
        if text:
            self._history.append(text)
            self._persist_entry(text)
            self._history_index = -1
            self._history_draft = ""
            self.post_message(self.Submitted(text))
            self.clear()

    def action_newline(self) -> None:
        self.insert("\n")

    def action_history_up(self) -> None:
        if not self._history:
            return
        if self._history_index == -1:
            self._history_draft = self.text
            self._history_index = len(self._history) - 1
        elif self._history_index > 0:
            self._history_index -= 1
        self.clear()
        self.insert(self._history[self._history_index])

    def action_history_down(self) -> None:
        if self._history_index == -1:
            return
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            text = self._history[self._history_index]
        else:
            self._history_index = -1
            text = self._history_draft
        self.clear()
        self.insert(text)


class ToolCallBlock(Static):
    def __init__(self, tool_name: str, arguments: dict[str, Any], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.tool_name = tool_name
        self.arguments = arguments
        self.update(self._render("running"))

    def _render(self, status: str, output: str = "") -> str:
        label = self.arguments.get("file_path") or self.arguments.get("command") or self.arguments
        if status == "running":
            return f"[dim]> {self.tool_name}[/dim] {label}"
        if status == "error":
            return f"[red]x {self.tool_name}[/red] {label}\n[dim]{output}[/dim]"
        return f"[green]+ {self.tool_name}[/green] {label}\n[dim]{output}[/dim]"

    def finish(self, output: str, is_error: bool) -> None:
        self.update(self._render("error" if is_error else "done", output))


class MiniCodeApp(App):
    CSS_PATH = "styles.tcss"
    BINDINGS = [Binding("ctrl+c", "quit", "Quit")]

    def __init__(
        self,
        providers: list[ProviderConfig],
        permission_mode: PermissionMode = PermissionMode.DEFAULT,
        mcp_servers: list[MCPServerConfig] | None = None,
        worktree_config: Any = None,
        raw_hooks: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.providers = providers
        self.permission_mode = permission_mode
        self.mcp_servers = mcp_servers or []
        self.worktree_config = worktree_config
        self.hook_engine = HookEngine(load_hooks(raw_hooks or []))
        self.work_dir = os.getcwd()
        self.conversation = ConversationManager()
        self.agent: Agent | None = None
        self._active_response: Markdown | None = None
        self._tool_blocks: dict[str, ToolCallBlock] = {}
        self._running_task: asyncio.Task | None = None
        self.command_registry = CommandRegistry()
        register_all_commands(self.command_registry)
        self.session_manager = SessionManager(self.work_dir)
        self.session: Session | None = None
        self.memory_manager = MemoryManager(self.work_dir)
        self.mcp_manager = MCPManager()
        self.skill_loader = SkillLoader(self.work_dir)
        self.agent_loader = AgentLoader(self.work_dir)
        self.trace_manager = TraceManager(self.work_dir)
        self.task_manager = TaskManager(self.trace_manager)
        self.team_manager = TeamManager()
        self.worktree_manager = WorktreeManager(
            self.work_dir,
            config=self.worktree_config,
        )

    def compose(self) -> ComposeResult:
        yield Static("Mini Code", id="title-bar")
        with Vertical(id="main"):
            yield VerticalScroll(id="chat-area")
            with Vertical(id="input-area"):
                yield ChatInput(id="chat-input")
                with Horizontal(id="status-bar"):
                    yield Static("", id="mode-label")
                    yield Static("", id="model-label")

    async def on_mount(self) -> None:
        input_widget = self.query_one("#chat-input", ChatInput)
        input_widget.load_history(self.work_dir)
        self.query_one("#mode-label", Static).update(f"mode: {self.permission_mode.value}")
        provider = self.providers[0]
        self.query_one("#model-label", Static).update(provider.model)
        self.session = self.session_manager.create()
        await self._initialize_agent(provider)
        self._append_system("Ready.")

    async def _initialize_agent(self, provider: ProviderConfig) -> None:
        await resolve_context_window(provider)
        client = create_client(provider)
        home = Path.home()
        checker = PermissionChecker(
            detector=DangerousCommandDetector(),
            sandbox=PathSandbox(self.work_dir),
            rule_engine=RuleEngine(
                user_rules_path=home / ".mini_code" / "permissions.yaml",
                project_rules_path=Path(self.work_dir) / ".mini_code" / "permissions.yaml",
                local_rules_path=Path(self.work_dir) / ".mini_code" / "permissions.local.yaml",
            ),
            mode=self.permission_mode,
        )
        registry = create_default_registry(
            file_cache=FileCache(),
            file_history=FileHistory(self.work_dir, "interactive"),
            agent_loader=self.agent_loader,
            task_manager=self.task_manager,
            team_manager=self.team_manager,
            work_dir=self.work_dir,
        )
        self.mcp_manager.load_configs(self.mcp_servers)
        for error in await self.mcp_manager.register_all_tools(registry):
            self._append_system(error)
        self.agent = Agent(
            client=client,
            registry=registry,
            protocol=provider.protocol,
            work_dir=self.work_dir,
            permission_checker=checker,
            context_window=provider.get_context_window(),
            instructions_content=load_instructions(self.work_dir),
            hook_engine=self.hook_engine,
        )
        self.agent.session = self.session
        self.agent.set_skill_catalog(self.skill_loader.catalog_text())
        self.agent.set_agent_catalog(self.agent_loader.catalog_text())

    def _chat(self) -> VerticalScroll:
        return self.query_one("#chat-area", VerticalScroll)

    def _append_system(self, text: str) -> None:
        self._chat().mount(Static(f"[dim]{text}[/dim]", classes="system-message"))

    def _append_user(self, text: str) -> None:
        self._chat().mount(Markdown(f"**You**\n\n{text}", classes="message user-message"))

    def _ensure_response(self) -> Markdown:
        if self._active_response is None:
            self._active_response = Markdown("", classes="message ai-message")
            self._chat().mount(self._active_response)
        return self._active_response

    async def on_chat_input_submitted(self, message: ChatInput.Submitted) -> None:
        name, args, is_command = parse_command(message.text)
        if is_command:
            await self._handle_command(name, args)
            return

        if self.agent is None:
            self._append_system("Agent is still starting.")
            return
        if self._running_task is not None and not self._running_task.done():
            self._append_system("A turn is already running.")
            return
        self._append_user(message.text)
        self.conversation.add_user_message(message.text)
        self._active_response = None
        self._tool_blocks.clear()
        self._running_task = asyncio.create_task(self._run_agent_turn())

    async def _run_agent_turn(self) -> None:
        assert self.agent is not None
        try:
            async for event in self.agent.run(self.conversation):
                if isinstance(event, StreamText):
                    response = self._ensure_response()
                    response.update((response.markdown or "") + event.text)
                elif isinstance(event, ThinkingText):
                    self._append_system("Thinking...")
                elif isinstance(event, ToolUseEvent):
                    block = ToolCallBlock(event.tool_name, event.arguments)
                    self._tool_blocks[event.tool_id] = block
                    self._chat().mount(block)
                elif isinstance(event, ToolResultEvent):
                    block = self._tool_blocks.get(event.tool_id)
                    if block:
                        block.finish(event.output, event.is_error)
                elif isinstance(event, PermissionRequest):
                    widget = InlinePermissionWidget(event.tool_name, event.description)
                    widget._permission_future = event.future  # type: ignore[attr-defined]
                    self._chat().mount(widget)
                elif isinstance(event, UsageEvent):
                    self.query_one("#mode-label", Static).update(
                        f"mode: {self.permission_mode.value} tokens: {event.input_tokens}/{event.output_tokens}"
                    )
                elif isinstance(event, ErrorEvent):
                    self._chat().mount(Static(f"[red]{event.message}[/red]", classes="error-message"))
                elif isinstance(event, TurnComplete):
                    self._active_response = None
                elif isinstance(event, LoopComplete):
                    self._active_response = None
                    break
        except Exception as exc:
            self._chat().mount(Static(f"[red]{exc}[/red]", classes="error-message"))

    async def _handle_command(self, name: str, args: str) -> None:
        if not name:
            self.add_system_message("Use /help to see available commands.")
            return
        command = self.command_registry.find(name)
        if command is None:
            self.add_system_message(f"Unknown command: /{name}. Use /help.")
            return
        ctx = CommandContext(
            args=args,
            agent=self.agent,
            conversation=self.conversation,
            session=None,
            session_manager=self.session_manager,
            memory_manager=self.memory_manager,
            ui=self,
            config={
                "registry": self.command_registry,
                "command_name": name,
                "mcp_manager": self.mcp_manager,
                "mcp_servers": self.mcp_servers,
                "skill_loader": self.skill_loader,
                "agent_loader": self.agent_loader,
                "task_manager": self.task_manager,
                "team_manager": self.team_manager,
                "trace_manager": self.trace_manager,
                "worktree_manager": self.worktree_manager,
            },
        )
        await command.handler(ctx)

    async def on_unmount(self) -> None:
        await self.mcp_manager.shutdown()

    def add_system_message(self, text: str) -> None:
        self._append_system(text)

    def send_user_message(self, text: str) -> None:
        self.post_message(ChatInput.Submitted(text))

    def set_plan_mode(self, enabled: bool) -> None:
        if self.agent:
            self.agent.set_permission_mode(
                PermissionMode.PLAN if enabled else PermissionMode.DEFAULT
            )

    def get_token_count(self) -> tuple[int, int]:
        if self.agent is None:
            return 0, 0
        return self.agent.total_input_tokens, self.agent.total_output_tokens

    def refresh_status(self) -> None:
        mode = self.agent.permission_mode.value if self.agent else self.permission_mode.value
        self.query_one("#mode-label", Static).update(f"mode: {mode}")

    def clear_chat(self) -> None:
        chat = self._chat()
        for child in list(chat.children):
            child.remove()

    def on_inline_permission_widget_responded(
        self,
        message: InlinePermissionWidget.Responded,
    ) -> None:
        future = getattr(message.control, "_permission_future", None)
        if future is not None and not future.done():
            future.set_result(message.response)
        message.control.remove()
