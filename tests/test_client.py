from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from mini_code.client import (
    AuthenticationError,
    OpenAICompatClient,
    _mark_last_tool_for_cache,
    _mark_last_user_tail_for_cache,
    _supports_adaptive_thinking,
    resolve_context_window,
)
from mini_code.config import ProviderConfig


def _provider(**overrides: object) -> ProviderConfig:
    values = {
        "name": "main",
        "protocol": "anthropic",
        "base_url": "https://example.test",
        "model": "claude-sonnet-4-6",
        "api_key": "key",
    }
    values.update(overrides)
    return ProviderConfig(**values)


def test_mark_last_user_tail_for_cache_string_content() -> None:
    messages = [{"role": "user", "content": "hello"}]

    _mark_last_user_tail_for_cache(messages)

    assert isinstance(messages[0]["content"], list)
    assert messages[0]["content"][0]["cache_control"] == {"type": "ephemeral"}


def test_mark_last_user_tail_for_cache_block_content() -> None:
    messages = [{"role": "user", "content": [{"type": "text", "text": "hello"}]}]

    _mark_last_user_tail_for_cache(messages)

    assert messages[0]["content"][0]["cache_control"] == {"type": "ephemeral"}


def test_mark_last_tool_for_cache_copies_last_tool() -> None:
    tools = [
        {"name": "read", "input_schema": {}},
        {"name": "write", "input_schema": {}},
    ]

    marked = _mark_last_tool_for_cache(tools)

    assert "cache_control" not in tools[-1]
    assert marked[-1]["cache_control"] == {"type": "ephemeral"}


@pytest.mark.parametrize(
    "model, expected",
    [
        ("claude-sonnet-4-6", True),
        ("claude-opus-4-5", False),
        ("gpt-4o", False),
    ],
)
def test_supports_adaptive_thinking(model: str, expected: bool) -> None:
    assert _supports_adaptive_thinking(model) is expected


def test_openai_compat_tool_conversion() -> None:
    converted = OpenAICompatClient._convert_tools(
        [
            {
                "name": "read",
                "description": "Read a file",
                "input_schema": {"type": "object"},
            }
        ]
    )

    assert converted == [
        {
            "type": "function",
            "function": {
                "name": "read",
                "description": "Read a file",
                "parameters": {"type": "object"},
            },
        }
    ]


def test_resolve_context_window_fetch_success_is_cached() -> None:
    provider = _provider()
    fake = AsyncMock()
    fake.fetch_model_context_window = AsyncMock(return_value=555_000)

    with patch("mini_code.client.create_client", return_value=fake) as make_client:
        asyncio.run(resolve_context_window(provider))
        asyncio.run(resolve_context_window(provider))

    assert provider.get_context_window() == 555_000
    make_client.assert_called_once()


def test_resolve_context_window_degrades_on_client_error() -> None:
    provider = _provider(model="claude-sonnet-4-6")

    with patch(
        "mini_code.client.create_client",
        side_effect=AuthenticationError("missing key"),
    ):
        asyncio.run(resolve_context_window(provider))

    assert provider.get_context_window() == 200_000


def test_resolve_context_window_skips_non_anthropic_provider() -> None:
    provider = _provider(protocol="openai-compat", model="gpt-4o")

    with patch("mini_code.client.create_client") as make_client:
        asyncio.run(resolve_context_window(provider))

    make_client.assert_not_called()
    assert provider.get_context_window() == 128_000
