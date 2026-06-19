from __future__ import annotations

from pydantic import BaseModel, Field

from mini_code.teams import TeamManager, TeamMember
from mini_code.tools.base import Tool, ToolResult


class TeamCreateParams(BaseModel):
    name: str = Field(description="Team name")
    members: list[str] = Field(
        default_factory=list,
        description="Members in 'name:role:description' format",
    )


class TeamDeleteParams(BaseModel):
    name: str = Field(description="Team name to delete")


class SendMessageParams(BaseModel):
    team_name: str = Field(description="Team name")
    sender: str = Field(default="user", description="Sender name")
    recipient: str = Field(default="all", description="Recipient member name or all")
    content: str = Field(description="Message content")


class TeamCreate(Tool):
    name = "TeamCreate"
    description = "Create or replace an in-process team of Mini Code agents."
    params_model = TeamCreateParams
    category = "command"

    def __init__(self, manager: TeamManager) -> None:
        self.manager = manager

    async def execute(self, params: TeamCreateParams) -> ToolResult:
        members = [_parse_member(value) for value in params.members]
        team = self.manager.create(params.name, members)
        return ToolResult(
            output=f"Created team {team.name} with {len(team.members)} member(s)."
        )


class TeamDelete(Tool):
    name = "TeamDelete"
    description = "Delete an in-process Mini Code team."
    params_model = TeamDeleteParams
    category = "command"

    def __init__(self, manager: TeamManager) -> None:
        self.manager = manager

    async def execute(self, params: TeamDeleteParams) -> ToolResult:
        deleted = self.manager.delete(params.name)
        if not deleted:
            return ToolResult(output=f"Team not found: {params.name}", is_error=True)
        return ToolResult(output=f"Deleted team {params.name}.")


class SendMessage(Tool):
    name = "SendMessage"
    description = "Send a message to a member or everyone in a Mini Code team."
    params_model = SendMessageParams
    category = "command"

    def __init__(self, manager: TeamManager) -> None:
        self.manager = manager

    async def execute(self, params: SendMessageParams) -> ToolResult:
        try:
            message = self.manager.send_message(
                params.team_name,
                params.sender,
                params.recipient,
                params.content,
            )
        except ValueError as exc:
            return ToolResult(output=str(exc), is_error=True)
        return ToolResult(
            output=(
                f"Sent {message.id} in {message.team_name}: "
                f"{message.sender} -> {message.recipient}"
            )
        )


def _parse_member(value: str) -> TeamMember:
    parts = value.split(":", 2)
    name = parts[0].strip()
    role = parts[1].strip() if len(parts) > 1 and parts[1].strip() else "assistant"
    description = parts[2].strip() if len(parts) > 2 else ""
    return TeamMember(name=name, role=role, description=description)
