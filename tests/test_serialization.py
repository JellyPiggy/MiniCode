from __future__ import annotations

from mini_code.conversation import (
    ConversationManager,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
)
from mini_code.serialization import (
    build_anthropic_messages,
    build_chat_completion_messages,
    build_messages,
    build_openai_input,
)


def test_anthropic_preserves_signed_thinking_at_head() -> None:
    conv = ConversationManager()
    conv.add_assistant_message(
        "answer",
        tool_uses=[
            ToolUseBlock(
                tool_use_id="tu-1",
                tool_name="bash",
                arguments={"command": "ls"},
            )
        ],
        thinking_blocks=[ThinkingBlock(thinking="let me think", signature="sig-1")],
    )

    messages = build_anthropic_messages(conv.get_messages())
    content = messages[0]["content"]

    assert content[0]["type"] == "thinking"
    assert content[0]["signature"] == "sig-1"
    assert content[-1]["type"] == "tool_use"


def test_anthropic_tool_results_become_user_blocks() -> None:
    conv = ConversationManager()
    conv.add_tool_results_message(
        [ToolResultBlock(tool_use_id="tu-1", content="out", is_error=False)]
    )

    messages = build_anthropic_messages(conv.get_messages())

    assert messages[0]["role"] == "user"
    assert messages[0]["content"][0]["type"] == "tool_result"
    assert messages[0]["content"][0]["tool_use_id"] == "tu-1"


def test_anthropic_merges_system_reminder_into_previous_user() -> None:
    conv = ConversationManager()
    conv.add_user_message("hello")
    conv.add_system_reminder("note")

    messages = build_anthropic_messages(conv.get_messages())

    assert len(messages) == 1
    assert "hello" in messages[0]["content"]
    assert "system-reminder" in messages[0]["content"]


def test_openai_input_tool_use_as_function_call() -> None:
    conv = ConversationManager()
    conv.add_assistant_message(
        "text",
        tool_uses=[
            ToolUseBlock(
                tool_use_id="tu-1",
                tool_name="bash",
                arguments={"command": "ls"},
            )
        ],
    )

    messages = build_openai_input(conv.get_messages())

    assert len(messages) == 2
    assert messages[0]["role"] == "assistant"
    assert messages[1]["type"] == "function_call"
    assert messages[1]["name"] == "bash"


def test_openai_input_tool_results_as_function_call_output() -> None:
    conv = ConversationManager()
    conv.add_tool_results_message([ToolResultBlock(tool_use_id="tu-1", content="out")])

    messages = build_openai_input(conv.get_messages())

    assert messages[0]["type"] == "function_call_output"
    assert messages[0]["output"] == "out"


def test_chat_completion_uses_tool_calls_and_skips_thinking() -> None:
    conv = ConversationManager()
    conv.add_assistant_message(
        "text",
        tool_uses=[
            ToolUseBlock(
                tool_use_id="tu-1",
                tool_name="bash",
                arguments={"command": "ls"},
            )
        ],
        thinking_blocks=[ThinkingBlock(thinking="t", signature="sig")],
    )

    messages = build_chat_completion_messages(conv.get_messages())

    assert messages[0]["role"] == "assistant"
    assert messages[0]["tool_calls"][0]["function"]["name"] == "bash"
    assert "thinking" not in str(messages)


def test_build_messages_dispatch_by_protocol() -> None:
    conv = ConversationManager()
    conv.add_user_message("hi")
    messages = conv.get_messages()

    assert build_messages(messages, "anthropic") == build_anthropic_messages(messages)
    assert build_messages(messages, "openai") == build_openai_input(messages)
    assert build_messages(messages, "openai-compat") == build_chat_completion_messages(
        messages
    )
