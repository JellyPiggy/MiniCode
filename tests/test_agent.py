from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path
from typing import Any, AsyncIterator

from mini_code.agent import (
    Agent,
    ErrorEvent,
    LoopComplete,
    PermissionRequest,
    PermissionResponse,
    StreamText,
    ToolResultEvent,
    ToolUseEvent,
    TurnComplete,
    UsageEvent,
    partition_tool_calls,
)
from mini_code.client import LLMClient
from mini_code.conversation import ConversationManager
from mini_code.events import StreamEnd, StreamEvent, TextDelta, ToolCallComplete
from mini_code.hooks import HookEngine
from mini_code.hooks.models import HookAction, HookDefinition
from mini_code.memory import SessionManager
from mini_code.permissions import (
    DangerousCommandDetector,
    PathSandbox,
    PermissionChecker,
    PermissionMode,
    RuleEngine,
)
from mini_code.serialization import build_anthropic_messages
from mini_code.tools import create_default_registry


class MockLLMClient(LLMClient):
    def __init__(self, responses: list[list[StreamEvent]]) -> None:
        self._responses = list(responses)
        self._call_index = 0

    async def stream(
        self,
        conversation: ConversationManager,
        system: str = "",
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[StreamEvent]:
        if self._call_index >= len(self._responses):
            yield TextDelta(text="No more responses")
            yield StreamEnd(stop_reason="end_turn", input_tokens=1, output_tokens=1)
            return
        events = self._responses[self._call_index]
        self._call_index += 1
        for event in events:
            yield event


def collect_events(agent: Agent, conv: ConversationManager) -> list[Any]:
    async def _collect() -> list[Any]:
        events: list[Any] = []
        async for event in agent.run(conv):
            events.append(event)
            if isinstance(event, PermissionRequest):
                event.future.set_result(PermissionResponse.DENY)
        return events

    return asyncio.run(_collect())


def grouped(events: list[Any]) -> dict[str, list[Any]]:
    result: dict[str, list[Any]] = {
        "text": [],
        "tool_use": [],
        "tool_result": [],
        "turn": [],
        "loop": [],
        "usage": [],
        "error": [],
        "permission": [],
    }
    for event in events:
        if isinstance(event, StreamText):
            result["text"].append(event)
        elif isinstance(event, ToolUseEvent):
            result["tool_use"].append(event)
        elif isinstance(event, ToolResultEvent):
            result["tool_result"].append(event)
        elif isinstance(event, TurnComplete):
            result["turn"].append(event)
        elif isinstance(event, LoopComplete):
            result["loop"].append(event)
        elif isinstance(event, UsageEvent):
            result["usage"].append(event)
        elif isinstance(event, ErrorEvent):
            result["error"].append(event)
        elif isinstance(event, PermissionRequest):
            result["permission"].append(event)
    return result


def test_agent_runs_single_tool_then_final_answer(tmp_path: Path) -> None:
    readme = tmp_path / "README.md"
    readme.write_text("Mini Code", encoding="utf-8")
    client = MockLLMClient(
        [
            [
                TextDelta("Reading."),
                ToolCallComplete("t1", "ReadFile", {"file_path": str(readme)}),
                StreamEnd("end_turn", input_tokens=10, output_tokens=20),
            ],
            [
                TextDelta("The file mentions Mini Code."),
                StreamEnd("end_turn", input_tokens=30, output_tokens=15),
            ],
        ]
    )
    agent = Agent(client, create_default_registry(), "anthropic", work_dir=str(tmp_path))
    conv = ConversationManager()
    conv.add_user_message("Read README")

    events = collect_events(agent, conv)
    result = grouped(events)

    assert len(result["tool_use"]) == 1
    assert result["tool_use"][0].tool_name == "ReadFile"
    assert len(result["tool_result"]) == 1
    assert "Mini Code" in result["tool_result"][0].output
    assert result["loop"][0].total_turns == 2


def test_agent_splices_multiple_tool_results_into_one_message(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    client = MockLLMClient(
        [
            [
                TextDelta("Reading two files."),
                ToolCallComplete("t1", "ReadFile", {"file_path": str(tmp_path / "a.txt")}),
                ToolCallComplete("t2", "ReadFile", {"file_path": str(tmp_path / "b.txt")}),
                StreamEnd("end_turn", input_tokens=10, output_tokens=20),
            ],
            [TextDelta("Done."), StreamEnd("end_turn", input_tokens=30, output_tokens=10)],
        ]
    )
    agent = Agent(client, create_default_registry(), "anthropic", work_dir=str(tmp_path))
    conv = ConversationManager()
    conv.add_user_message("Read both")

    collect_events(agent, conv)
    messages = build_anthropic_messages(conv.get_messages())

    assistant = next(
        message
        for message in messages
        if message["role"] == "assistant"
        and isinstance(message["content"], list)
        and any(block.get("type") == "tool_use" for block in message["content"])
    )
    tool_results = next(
        message
        for message in messages
        if message["role"] == "user"
        and isinstance(message["content"], list)
        and any(block.get("type") == "tool_result" for block in message["content"])
    )
    assert assistant["role"] == "assistant"
    assert len(assistant["content"]) == 3
    assert tool_results["role"] == "user"
    assert len(tool_results["content"]) == 2
    assert tool_results["content"][0]["tool_use_id"] == "t1"
    assert tool_results["content"][1]["tool_use_id"] == "t2"


def test_agent_stops_at_max_iterations(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text("x", encoding="utf-8")
    responses = [
        [
            TextDelta(f"Step {index}"),
            ToolCallComplete(f"t{index}", "ReadFile", {"file_path": str(path)}),
            StreamEnd("end_turn", input_tokens=1, output_tokens=1),
        ]
        for index in range(5)
    ]
    agent = Agent(
        MockLLMClient(responses),
        create_default_registry(),
        "anthropic",
        work_dir=str(tmp_path),
        max_iterations=2,
    )
    conv = ConversationManager()
    conv.add_user_message("Loop")

    result = grouped(collect_events(agent, conv))

    assert len(result["error"]) == 1
    assert "maximum iterations" in result["error"][0].message


def test_agent_stops_after_three_unknown_tools(tmp_path: Path) -> None:
    responses = [
        [
            ToolCallComplete(f"t{index}", "NoSuchTool", {}),
            StreamEnd("end_turn", input_tokens=1, output_tokens=1),
        ]
        for index in range(3)
    ]
    agent = Agent(
        MockLLMClient(responses),
        create_default_registry(),
        "anthropic",
        work_dir=str(tmp_path),
    )
    conv = ConversationManager()
    conv.add_user_message("Try tools")

    result = grouped(collect_events(agent, conv))

    assert len(result["error"]) == 1
    assert "unknown tool" in result["error"][0].message


def test_agent_usage_accumulates(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text("x", encoding="utf-8")
    client = MockLLMClient(
        [
            [
                ToolCallComplete("t1", "ReadFile", {"file_path": str(path)}),
                StreamEnd("end_turn", input_tokens=100, output_tokens=50),
            ],
            [
                TextDelta("Done."),
                StreamEnd("end_turn", input_tokens=200, output_tokens=80),
            ],
        ]
    )
    agent = Agent(client, create_default_registry(), "anthropic", work_dir=str(tmp_path))
    conv = ConversationManager()
    conv.add_user_message("Test")

    usage = grouped(collect_events(agent, conv))["usage"]

    assert usage[0].input_tokens == 100
    assert usage[0].output_tokens == 50
    assert usage[1].input_tokens == 300
    assert usage[1].output_tokens == 130


def test_agent_emits_permission_request_and_uses_denial(tmp_path: Path) -> None:
    client = MockLLMClient(
        [
            [
                ToolCallComplete(
                    "t1",
                    "WriteFile",
                    {"file_path": str(tmp_path / "x.txt"), "content": "hi"},
                ),
                StreamEnd("end_turn", input_tokens=1, output_tokens=1),
            ],
            [TextDelta("I cannot write it."), StreamEnd("end_turn", input_tokens=1, output_tokens=1)],
        ]
    )
    checker = PermissionChecker(
        detector=DangerousCommandDetector(),
        sandbox=PathSandbox(str(tmp_path)),
        rule_engine=RuleEngine(),
        mode=PermissionMode.DEFAULT,
    )
    agent = Agent(
        client,
        create_default_registry(),
        "anthropic",
        work_dir=str(tmp_path),
        permission_checker=checker,
    )
    conv = ConversationManager()
    conv.add_user_message("Write")

    result = grouped(collect_events(agent, conv))

    assert len(result["permission"]) == 1
    assert result["tool_result"][0].is_error is True
    assert "rejected" in result["tool_result"][0].output
    assert not (tmp_path / "x.txt").exists()


def test_run_to_completion_returns_final_turn_text(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text("Mini Code", encoding="utf-8")
    client = MockLLMClient(
        [
            [
                TextDelta("Reading."),
                ToolCallComplete("t1", "ReadFile", {"file_path": str(path)}),
                StreamEnd("end_turn", input_tokens=1, output_tokens=1),
            ],
            [TextDelta("Final answer."), StreamEnd("end_turn", input_tokens=1, output_tokens=1)],
        ]
    )
    agent = Agent(client, create_default_registry(), "anthropic", work_dir=str(tmp_path))

    result = asyncio.run(agent.run_to_completion("Read README"))

    assert result == "Final answer."


def test_agent_persists_messages_to_session(tmp_path: Path) -> None:
    client = MockLLMClient(
        [[TextDelta("Hello."), StreamEnd("end_turn", input_tokens=1, output_tokens=1)]]
    )
    manager = SessionManager(str(tmp_path))
    session = manager.create()
    agent = Agent(client, create_default_registry(), "anthropic", work_dir=str(tmp_path))
    agent.session = session
    conv = ConversationManager()
    conv.add_user_message("Hi")

    collect_events(agent, conv)
    session_id = session.session_id
    session.close()

    resumed = manager.resume(session_id)
    assert resumed is not None
    assert resumed.conversation.history[-1].content == "Hello."
    resumed.session.close()


def test_agent_collects_post_tool_hook_prompt(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text("Mini Code", encoding="utf-8")
    client = MockLLMClient(
        [
            [
                ToolCallComplete("t1", "ReadFile", {"file_path": str(path)}),
                StreamEnd("end_turn", input_tokens=1, output_tokens=1),
            ],
            [TextDelta("Done."), StreamEnd("end_turn", input_tokens=1, output_tokens=1)],
        ]
    )
    hook_engine = HookEngine(
        [
            HookDefinition(
                event="post_tool_use",
                matcher={"tool_name": "ReadFile"},
                actions=[HookAction(type="prompt", value="read hook")],
            )
        ]
    )
    agent = Agent(
        client,
        create_default_registry(),
        "anthropic",
        work_dir=str(tmp_path),
        hook_engine=hook_engine,
    )
    conv = ConversationManager()
    conv.add_user_message("Read README")

    result = grouped(collect_events(agent, conv))

    assert result["tool_result"][0].is_error is False
    assert "read hook" in agent._hook_prompts


def test_agent_appends_post_tool_hook_output(tmp_path: Path) -> None:
    path = tmp_path / "README.md"
    path.write_text("Mini Code", encoding="utf-8")
    client = MockLLMClient(
        [
            [
                ToolCallComplete("t1", "ReadFile", {"file_path": str(path)}),
                StreamEnd("end_turn", input_tokens=1, output_tokens=1),
            ],
            [TextDelta("Done."), StreamEnd("end_turn", input_tokens=1, output_tokens=1)],
        ]
    )
    hook_engine = HookEngine(
        [
            HookDefinition(
                event="post_tool_use",
                matcher={"tool_name": "ReadFile"},
                actions=[HookAction(type="command", value="python -c \"print('hooked')\"")],
            )
        ]
    )
    agent = Agent(
        client,
        create_default_registry(),
        "anthropic",
        work_dir=str(tmp_path),
        hook_engine=hook_engine,
    )
    conv = ConversationManager()
    conv.add_user_message("Read README")

    result = grouped(collect_events(agent, conv))

    assert "Hook output:" in result["tool_result"][0].output
    assert "hooked" in result["tool_result"][0].output


def test_partition_tool_calls_groups_concurrent_reads() -> None:
    calls = [
        ToolCallComplete("1", "ReadFile", {}),
        ToolCallComplete("2", "ReadFile", {}),
        ToolCallComplete("3", "EditFile", {}),
        ToolCallComplete("4", "ReadFile", {}),
    ]
    batches = partition_tool_calls(calls, create_default_registry())

    assert len(batches) == 3
    assert batches[0].concurrent is True
    assert len(batches[0].calls) == 2
    assert batches[1].concurrent is False
    assert batches[2].concurrent is True


def test_cli_prompt_reports_missing_config() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "mini_code", "-p", "hello"],
        cwd=str(Path.cwd()),
        text=True,
        capture_output=True,
    )

    assert result.returncode == 1
    assert "No config file found" in result.stderr
