from __future__ import annotations

import logging

from mini_code.config import MCPServerConfig
from mini_code.mcp.client import MCPClient
from mini_code.mcp.tool_wrapper import MCPToolWrapper
from mini_code.tools import ToolRegistry

logger = logging.getLogger(__name__)


class MCPManager:
    def __init__(self) -> None:
        self._configs: dict[str, MCPServerConfig] = {}
        self._clients: dict[str, MCPClient] = {}

    def load_configs(self, configs: list[MCPServerConfig]) -> None:
        for config in configs:
            self._configs[config.name] = config

    async def register_all_tools(self, registry: ToolRegistry) -> list[str]:
        errors: list[str] = []
        for name, config in self._configs.items():
            try:
                client = MCPClient(config)
                await client.connect()
                self._clients[name] = client
                for tool_def in await client.list_tools():
                    registry.register(MCPToolWrapper(name, tool_def, client))
            except Exception as exc:
                message = f"MCP server '{name}': {exc}"
                logger.warning(message)
                errors.append(message)
        return errors

    async def get_client(self, name: str) -> MCPClient | None:
        client = self._clients.get(name)
        if client is None:
            config = self._configs.get(name)
            if config is None:
                return None
            client = MCPClient(config)
            await client.connect()
            self._clients[name] = client
            return client
        if not client.is_alive:
            await client.close()
            client = MCPClient(self._configs[name])
            await client.connect()
            self._clients[name] = client
        return client

    async def shutdown(self) -> None:
        for client in self._clients.values():
            await client.close()
        self._clients.clear()
