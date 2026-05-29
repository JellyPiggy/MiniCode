from __future__ import annotations

try:
    from textual.app import ComposeResult
    from textual.binding import Binding
    from textual.containers import Vertical
    from textual.message import Message
    from textual.widgets import Static
except ImportError as exc:  # pragma: no cover
    raise RuntimeError("Textual is required for permission dialogs.") from exc

from mini_code.agent import PermissionResponse

_PERMISSION_OPTIONS = [
    ("Yes", PermissionResponse.ALLOW),
    ("Yes, and do not ask again for this pattern", PermissionResponse.ALLOW_ALWAYS),
    ("No", PermissionResponse.DENY),
]


class InlinePermissionWidget(Vertical, can_focus=True):
    BINDINGS = [
        Binding("up", "cursor_up", "Up", priority=True),
        Binding("down", "cursor_down", "Down", priority=True),
        Binding("enter", "select", "Select", priority=True),
        Binding("escape", "deny", "Deny", priority=True),
    ]

    class Responded(Message):
        def __init__(self, response: PermissionResponse) -> None:
            super().__init__()
            self.response = response

    def __init__(self, tool_name: str, description: str, **kwargs) -> None:
        super().__init__(id="permission-inline", **kwargs)
        self._tool_name = tool_name
        self._description = description
        self._cursor = 0

    def compose(self) -> ComposeResult:
        yield Static(self._content(), id="permission-content")

    def on_mount(self) -> None:
        self.focus()

    def _content(self) -> str:
        lines = [
            f"\n  [bold yellow]{self._tool_name}[/bold yellow]",
            f"  {self._description}",
            "  [dim]This action requires approval.[/dim]\n",
        ]
        for index, (label, _) in enumerate(_PERMISSION_OPTIONS):
            marker = "[bold cyan]>[/bold cyan]" if index == self._cursor else " "
            style = "bold" if index == self._cursor else "dim"
            lines.append(f" {marker} {index + 1}. [{style}]{label}[/{style}]")
        return "\n".join(lines)

    def _refresh(self) -> None:
        self.query_one("#permission-content", Static).update(self._content())

    def action_cursor_up(self) -> None:
        if self._cursor > 0:
            self._cursor -= 1
            self._refresh()

    def action_cursor_down(self) -> None:
        if self._cursor < len(_PERMISSION_OPTIONS) - 1:
            self._cursor += 1
            self._refresh()

    def action_select(self) -> None:
        _, response = _PERMISSION_OPTIONS[self._cursor]
        self.post_message(self.Responded(response))

    def action_deny(self) -> None:
        self.post_message(self.Responded(PermissionResponse.DENY))
