from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from mini_code.config import MCPServerConfig, load_config
from mini_code.mcp.manager import MCPManager
from mini_code.mcp.tool_wrapper import MCPToolWrapper, _extract_text, make_tool_def
from mini_code.tools import ToolRegistry


def test_load_config_accepts_mcp_mapping(tmp_path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
providers:
  - name: main
    protocol: anthropic
    base_url: https://example.test
    model: claude-sonnet-4-6
mcp_servers:
  docs:
    command: python
    args: ["server.py"]
""",
        encoding="utf-8",
    )

    config = load_config(path)

    assert len(config.mcp_servers) == 1
    assert config.mcp_servers[0].name == "docs"
    assert config.mcp_servers[0].is_stdio is True


def test_mcp_tool_wrapper_schema_and_name() -> None:
    tool_def = make_tool_def(
        "search",
        "Search docs",
        {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    )
    wrapper = MCPToolWrapper("docs", tool_def, AsyncMock())

    assert wrapper.name == "mcp_docs_search"
    assert wrapper.category == "command"
    assert wrapper.should_defer is True
    assert wrapper.get_schema()["input_schema"] == tool_def.inputSchema


def test_extract_text_handles_common_content_blocks() -> None:
    content = [
        SimpleNamespace(type="text", text="hello"),
        SimpleNamespace(type="image", mimeType="image/png"),
    ]

    assert _extract_text(content) == "hello\n[image: image/png]"
    assert _extract_text([]) == "(no output)"


def test_mcp_tool_wrapper_executes_call() -> None:
    client = AsyncMock()
    client.is_alive = True
    client.call_tool.return_value = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="result")],
        isError=False,
    )
    tool_def = make_tool_def(
        "lookup",
        "Lookup",
        {"type": "object", "properties": {"q": {"type": "string"}}, "required": ["q"]},
    )
    wrapper = MCPToolWrapper("docs", tool_def, client)
    params = wrapper.params_model(q="abc")

    result = asyncio.run(wrapper.execute(params))

    assert result.output == "result"
    assert result.is_error is False
    client.call_tool.assert_awaited_once_with("lookup", {"q": "abc"})


def test_mcp_manager_registers_tools_despite_partial_failure() -> None:
    good = MCPServerConfig(name="good", command="python")
    bad = MCPServerConfig(name="bad", command="missing")
    manager = MCPManager()
    manager.load_configs([bad, good])
    registry = ToolRegistry()

    with patch("mini_code.mcp.manager.MCPClient") as client_cls:
        good_client = AsyncMock()
        good_client.is_alive = True
        good_client.list_tools.return_value = [
            make_tool_def("search", "Search", {"type": "object", "properties": {}})
        ]
        bad_client = AsyncMock()
        bad_client.connect.side_effect = RuntimeError("boom")

        def factory(config):
            return bad_client if config.name == "bad" else good_client

        client_cls.side_effect = factory
        errors = asyncio.run(manager.register_all_tools(registry))

    assert len(errors) == 1
    assert "bad" in errors[0]
    assert registry.get("mcp_good_search") is not None
