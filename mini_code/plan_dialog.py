from __future__ import annotations

from enum import Enum

try:
    from textual.app import ComposeResult
    from textual.binding import Binding
    from textual.containers import Vertical
    from textual.message import Message
    from textual.widgets import Static
except ImportError as exc:  # pragma: no cover
    raise RuntimeError("Textual is required for plan dialogs.") from exc


class PlanChoice(str, Enum):
    YOLO = "yolo"
    MANUAL = "manual"
    FEEDBACK = "feedback"


_PLAN_OPTIONS = [
    ("Proceed and auto-approve actions", PlanChoice.YOLO),
    ("Proceed with manual approval", PlanChoice.MANUAL),
    ("Give feedback", PlanChoice.FEEDBACK),
]


class InlinePlanWidget(Vertical, can_focus=True):
    BINDINGS = [
        Binding("up", "cursor_up", "Up", priority=True),
        Binding("down", "cursor_down", "Down", priority=True),
        Binding("enter", "select", "Select", priority=True),
        Binding("escape", "cancel", "Cancel", priority=True),
    ]

    class Responded(Message):
        def __init__(self, choice: PlanChoice, feedback: str = "") -> None:
            super().__init__()
            self.choice = choice
            self.feedback = feedback

    def __init__(self, **kwargs) -> None:
        super().__init__(id="plan-inline", **kwargs)
        self._cursor = 0

    def compose(self) -> ComposeResult:
        yield Static(self._content(), id="plan-content")

    def on_mount(self) -> None:
        self.focus()

    def _content(self) -> str:
        lines = ["\n [bold]Mini Code is ready to execute the plan.[/bold]\n"]
        for index, (label, _) in enumerate(_PLAN_OPTIONS):
            marker = "[bold cyan]>[/bold cyan]" if index == self._cursor else " "
            style = "bold" if index == self._cursor else "dim"
            lines.append(f" {marker} {index + 1}. [{style}]{label}[/{style}]")
        return "\n".join(lines)

    def _refresh(self) -> None:
        self.query_one("#plan-content", Static).update(self._content())

    def action_cursor_up(self) -> None:
        if self._cursor > 0:
            self._cursor -= 1
            self._refresh()

    def action_cursor_down(self) -> None:
        if self._cursor < len(_PLAN_OPTIONS) - 1:
            self._cursor += 1
            self._refresh()

    def action_select(self) -> None:
        _, choice = _PLAN_OPTIONS[self._cursor]
        self.post_message(self.Responded(choice))

    def action_cancel(self) -> None:
        self.post_message(self.Responded(PlanChoice.MANUAL))
