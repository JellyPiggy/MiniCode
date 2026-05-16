from __future__ import annotations

import json
from typing import Any

from mini_code.conversation import Message


def build_anthropic_messages(messages: list[Message]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for message in messages:
        if message.tool_uses or message.thinking_blocks:
            content: list[dict[str, Any]] = []
            for thinking in message.thinking_blocks:
                content.append(
                    {
                        "type": "thinking",
                        "thinking": thinking.thinking,
                        "signature": thinking.signature,
                    }
                )
            if message.content:
                content.append({"type": "text", "text": message.content})
            for tool_use in message.tool_uses:
                content.append(
                    {
                        "type": "tool_use",
                        "id": tool_use.tool_use_id,
                        "name": tool_use.tool_name,
                        "input": tool_use.arguments,
                    }
                )
            if not content:
                content.append({"type": "text", "text": ""})
            result.append({"role": "assistant", "content": content})
        elif message.tool_results:
            content = []
            for tool_result in message.tool_results:
                content.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": tool_result.tool_use_id,
                        "content": tool_result.content,
                        "is_error": tool_result.is_error,
                    }
                )
            result.append({"role": "user", "content": content})
        else:
            if (
                message.role == "user"
                and result
                and result[-1]["role"] == "user"
                and isinstance(result[-1]["content"], str)
            ):
                result[-1]["content"] = result[-1]["content"] + "\n" + message.content
            else:
                result.append({"role": message.role, "content": message.content})
    return result


def build_openai_input(messages: list[Message]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for message in messages:
        if message.tool_uses:
            if message.content:
                result.append({"role": "assistant", "content": message.content})
            for tool_use in message.tool_uses:
                result.append(
                    {
                        "type": "function_call",
                        "name": tool_use.tool_name,
                        "call_id": tool_use.tool_use_id,
                        "arguments": json.dumps(tool_use.arguments),
                    }
                )
        elif message.tool_results:
            for tool_result in message.tool_results:
                result.append(
                    {
                        "type": "function_call_output",
                        "call_id": tool_result.tool_use_id,
                        "output": tool_result.content,
                    }
                )
        else:
            result.append({"role": message.role, "content": message.content})
    return result


def build_chat_completion_messages(messages: list[Message]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for message in messages:
        if message.tool_uses:
            tool_calls = []
            for tool_use in message.tool_uses:
                tool_calls.append(
                    {
                        "id": tool_use.tool_use_id,
                        "type": "function",
                        "function": {
                            "name": tool_use.tool_name,
                            "arguments": json.dumps(tool_use.arguments),
                        },
                    }
                )
            result.append(
                {
                    "role": "assistant",
                    "content": message.content or None,
                    "tool_calls": tool_calls,
                }
            )
        elif message.tool_results:
            for tool_result in message.tool_results:
                result.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_result.tool_use_id,
                        "content": tool_result.content,
                    }
                )
        else:
            result.append({"role": message.role, "content": message.content})
    return result


def build_messages(
    messages: list[Message],
    protocol: str = "anthropic",
) -> list[dict[str, Any]]:
    if protocol == "openai":
        return build_openai_input(messages)
    if protocol == "openai-compat":
        return build_chat_completion_messages(messages)
    return build_anthropic_messages(messages)
