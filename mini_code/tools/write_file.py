from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from mini_code.tools.base import Tool, ToolResult

if TYPE_CHECKING:
    from mini_code.cache import FileCache
    from mini_code.tools.file_state_cache import FileStateCache


class Params(BaseModel):
    file_path: str = Field(description="Path to the file to write")
    content: str = Field(description="Content to write to the file")


class WriteFile(Tool):
    name = "WriteFile"
    description = (
        "Write content to a file, creating parent directories if needed. "
        "Overwrites existing files. Existing files must be read first."
    )
    params_model = Params
    category = "write"

    def __init__(
        self,
        file_cache: "FileCache | None" = None,
        file_history: Any = None,
        file_state_cache: "FileStateCache | None" = None,
    ) -> None:
        self._cache = file_cache
        self.file_history = file_history
        self._state_cache = file_state_cache

    async def execute(self, params: Params) -> ToolResult:
        if self.file_history is not None:
            self.file_history.track_edit(params.file_path)

        path = Path(params.file_path)
        if self._state_cache and path.exists():
            resolved = str(path.resolve())
            ok, error_message = self._state_cache.check(resolved)
            if not ok:
                return ToolResult(output=error_message, is_error=True)

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(params.content, encoding="utf-8")
            resolved = str(path.resolve())
            if self._cache is not None:
                self._cache.invalidate(resolved)
            if self._state_cache:
                self._state_cache.update(resolved)
        except Exception as exc:
            return ToolResult(output=f"Error writing file: {exc}", is_error=True)

        return ToolResult(output=f"Successfully wrote to {params.file_path}")
