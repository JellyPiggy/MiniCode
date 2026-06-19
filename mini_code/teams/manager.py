from __future__ import annotations

from mini_code.teams.mailbox import MailMessage, Mailbox
from mini_code.teams.models import Team, TeamMember


class TeamManager:
    def __init__(self, mailbox: Mailbox | None = None) -> None:
        self.mailbox = mailbox or Mailbox()
        self._teams: dict[str, Team] = {}

    def create(self, name: str, members: list[TeamMember]) -> Team:
        team = Team(name=name, members=members)
        self._teams[name] = team
        return team

    def delete(self, name: str) -> bool:
        return self._teams.pop(name, None) is not None

    def get(self, name: str) -> Team | None:
        return self._teams.get(name)

    def list(self) -> list[Team]:
        return list(self._teams.values())

    def send_message(
        self,
        team_name: str,
        sender: str,
        recipient: str,
        content: str,
    ) -> MailMessage:
        team = self._teams.get(team_name)
        if team is None:
            raise ValueError(f"Team not found: {team_name}")
        if sender != "user" and not team.has_member(sender):
            raise ValueError(f"Sender is not in team '{team_name}': {sender}")
        if recipient != "all" and not team.has_member(recipient):
            raise ValueError(f"Recipient is not in team '{team_name}': {recipient}")
        return self.mailbox.send(team_name, sender, recipient, content)
