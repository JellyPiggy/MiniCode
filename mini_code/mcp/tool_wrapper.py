from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from pydantic import BaseModel, create_model

from mini_code.tools.base import Tool, ToolResult


def _build_params_model(tool_name: str, input_schema: dict[str, Any]) -> type[BaseModel]:
    properties = input_schema.get("properties", {})
    required = set(input_schema.get("required", []))
    field_definitions: dict[str, Any] = {}
    for name, prop in properties.items():
        py_type = _json_type_to_python(prop.get("type", "string"))
        field_definitions[name] = (py_type, ...) if name in required else (py_type | None, None)
    return create_model(f"{tool_name}Params", **field_definitions)


def _json_type_to_python(json_type: str) -> type:
    return {
        "string": str,
        "integer": int,
        "number": float,
        "boolean": bool,
        "object": dict,
        "array": list,
    }.get(json_type, str)


def _model_dump(model: BaseModel) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump(exclude_none=True)
    return model.dict(exclude_none=True)


def _extract_text(content: list[Any]) -> str:
    parts: list[str] = []
    for block in content:
        block_type = getattr(block, "type", "")
        if block_type == "text" or hasattr(block, "text"):
            parts.append(getattr(block, "text", ""))
        elif block_type == "image" or hasattr(block, "mimeType"):
            parts.append(f"[image: {getattr(block, 'mimeType', 'unknown')}]")
        elif hasattr(block, "resource"):
            resource = block.resource
            if hasattr(resource, "text"):
                parts.append(resource.text)
            else:
                parts.append(f"[resource: {getattr(resource, 'uri', 'unknown')}]")
    return "\n".join(part for part in parts if part) or "(no output)"


class MCPToolWrapper(Tool):
    def __init__(self, server_name: str, tool_def: Any, client: Any) -> None:
        self._server_name = server_name
        self._tool_def = tool_def
        self._client = client
        self.name = f"mcp_{server_name}_{tool_def.name}"
        self.description = tool_def.description or tool_def.name
        self.category = "command"
        self.is_concurrency_safe = False
        self.should_defer = True
        self.params_model = _build_params_model(tool_def.name, tool_def.inputSchema)

    @property
    def mcp_tool_name(self) -> str:
        return self._tool_def.name

    def get_schema(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self._tool_def.inputSchema,
        }

    async def execute(self, params: BaseModel) -> ToolResult:
        if not self._client.is_alive:
            try:
                await self._client.connect()
            except Exception as exc:
                return ToolResult(
                    output=f"MCP server '{self._server_name}' reconnect failed: {exc}",
                    is_error=True,
                )
        try:
            result = await self._client.call_tool(
                self._tool_def.name,
                _model_dump(params),
            )
        except Exception as exc:
            self._client._alive = False
            return ToolResult(output=f"MCP tool call failed: {exc}", is_error=True)

        return ToolResult(
            output=_extract_text(list(getattr(result, "content", []))),
            is_error=bool(getattr(result, "isError", False)),
        )


def make_tool_def(name: str, description: str, input_schema: dict[str, Any]) -> Any:
    return SimpleNamespace(name=name, description=description, inputSchema=input_schema)
