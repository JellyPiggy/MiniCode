from __future__ import annotations

import asyncio

from mini_code.teams import Mailbox, TeamManager, TeamMember
from mini_code.tools.team import (
    SendMessage,
    SendMessageParams,
    TeamCreate,
    TeamCreateParams,
    TeamDelete,
    TeamDeleteParams,
)


def test_mailbox_sends_and_filters_messages() -> None:
    mailbox = Mailbox()
    mailbox.send("core", "user", "reviewer", "please review")
    mailbox.send("core", "reviewer", "user", "done")
    mailbox.send("other", "user", "all", "hello")

    assert len(mailbox.list(team_name="core")) == 2
    assert mailbox.list(recipient="reviewer")[0].content == "please review"


def test_team_manager_creates_deletes_and_sends() -> None:
    manager = TeamManager()
    manager.create(
        "core",
        [
            TeamMember("reviewer", "review"),
            TeamMember("implementer", "build"),
        ],
    )

    message = manager.send_message("core", "user", "reviewer", "check this")

    assert message.id == "msg-0001"
    assert manager.get("core").has_member("implementer")
    assert manager.delete("core") is True
    assert manager.get("core") is None


def test_team_manager_rejects_unknown_member() -> None:
    manager = TeamManager()
    manager.create("core", [TeamMember("reviewer")])

    try:
        manager.send_message("core", "user", "missing", "hello")
    except ValueError as exc:
        assert "Recipient" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_team_tools_share_manager() -> None:
    manager = TeamManager()
    create = TeamCreate(manager)
    send = SendMessage(manager)
    delete = TeamDelete(manager)

    create_result = asyncio.run(
        create.execute(
            TeamCreateParams(
                name="core",
                members=["reviewer:review:Find issues"],
            )
        )
    )
    send_result = asyncio.run(
        send.execute(
            SendMessageParams(
                team_name="core",
                sender="user",
                recipient="reviewer",
                content="look",
            )
        )
    )
    delete_result = asyncio.run(delete.execute(TeamDeleteParams(name="core")))

    assert create_result.is_error is False
    assert "msg-0001" in send_result.output
    assert delete_result.output == "Deleted team core."
