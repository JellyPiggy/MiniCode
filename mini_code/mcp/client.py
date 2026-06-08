from __future__ import annotations

import logging
import os
from contextlib import AsyncExitStack
from typing import Any

import httpx

from mini_code.config import MCPServerConfig, build_child_env, resolve_env_vars

logger = logging.getLogger(__name__)


class MCPClient:
    def __init__(self, config: MCPServerConfig) -> None:
        self.config = config
        self.name = config.name
        self._session: Any = None
        self._stack: AsyncExitStack | None = None
        self._alive = False

    @property
    def is_alive(self) -> bool:
        return self._alive

    async def connect(self) -> None:
        if self._alive:
            return
        try:
            from mcp import ClientSession
            from mcp.client.stdio import StdioServerParameters, stdio_client
            from mcp.client.streamable_http import streamable_http_client
        except ImportError as exc:
            raise RuntimeError("The mcp package is required for MCP servers.") from exc

        self._stack = AsyncExitStack()
        await self._stack.__aenter__()
        try:
            if self.config.is_stdio:
                assert self.config.command is not None
                params = StdioServerParameters(
                    command=self.config.command,
                    args=self.config.args,
                    env=build_child_env(self.config.env),
                )
                devnull = open(os.devnull, "w")
                self._stack.callback(devnull.close)
                read, write = await self._stack.enter_async_context(
                    stdio_client(params, errlog=devnull)
                )
            else:
                assert self.config.url is not None
                headers = {
                    key: resolve_env_vars(value)
                    for key, value in self.config.headers.items()
                }
                http_client = httpx.AsyncClient(
                    headers=headers,
                    follow_redirects=True,
                )
                await self._stack.enter_async_context(http_client)
                stream = await self._stack.enter_async_context(
                    streamable_http_client(self.config.url, http_client=http_client)
                )
                read, write = stream[0], stream[1]

            session = await self._stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            self._session = session
            self._alive = True
        except Exception:
            await self._cleanup_stack()
            raise

    async def list_tools(self) -> list[Any]:
        assert self._session is not None
        result = await self._session.list_tools()
        return list(result.tools)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        assert self._session is not None
        return await self._session.call_tool(name, arguments)

    async def close(self) -> None:
        self._alive = False
        self._session = None
        await self._cleanup_stack()

    async def _cleanup_stack(self) -> None:
        if self._stack is not None:
            try:
                await self._stack.__aexit__(None, None, None)
            except Exception:
                logger.debug("Error closing MCP server '%s'", self.name, exc_info=True)
            self._stack = None
