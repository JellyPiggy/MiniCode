from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class MailMessage:
    id: str
    team_name: str
    sender: str
    recipient: str
    content: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class Mailbox:
    def __init__(self) -> None:
        self._counter = itertools.count(1)
        self._messages: list[MailMessage] = []

    def send(
        self,
        team_name: str,
        sender: str,
        recipient: str,
        content: str,
    ) -> MailMessage:
        message = MailMessage(
            id=f"msg-{next(self._counter):04d}",
            team_name=team_name,
            sender=sender,
            recipient=recipient,
            content=content,
        )
        self._messages.append(message)
        return message

    def list(
        self,
        team_name: str | None = None,
        recipient: str | None = None,
    ) -> list[MailMessage]:
        messages = self._messages
        if team_name is not None:
            messages = [message for message in messages if message.team_name == team_name]
        if recipient is not None:
            messages = [message for message in messages if message.recipient == recipient]
        return list(messages)
