from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

from mini_code.tools.base import Tool, ToolResult

if TYPE_CHECKING:
    from mini_code.cache import FileCache
    from mini_code.tools.file_state_cache import FileStateCache


class Params(BaseModel):
    file_path: str = Field(description="Path to the file to edit")
    old_string: str = Field(
        description="The exact string to find and replace, unique in the file"
    )
    new_string: str = Field(description="The replacement string")


class EditFile(Tool):
    name = "EditFile"
    description = (
        "Replace an exact string in a file. The old_string must appear exactly "
        "once. Files must be read before editing."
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
        if not path.exists():
            return ToolResult(
                output=f"Error: file not found: {params.file_path}",
                is_error=True,
            )

        if self._state_cache:
            resolved = str(path.resolve())
            ok, error_message = self._state_cache.check(resolved)
            if not ok:
                return ToolResult(output=error_message, is_error=True)

        try:
            content = path.read_text(encoding="utf-8")
        except Exception as exc:
            return ToolResult(output=f"Error reading file: {exc}", is_error=True)

        count = content.count(params.old_string)
        if count == 0:
            return ToolResult(output="Error: old_string not found in file", is_error=True)
        if count > 1:
            return ToolResult(
                output=f"Error: old_string found {count} times, must be unique",
                is_error=True,
            )

        new_content = content.replace(params.old_string, params.new_string, 1)
        try:
            path.write_text(new_content, encoding="utf-8")
            resolved = str(path.resolve())
            if self._cache is not None:
                self._cache.invalidate(resolved)
            if self._state_cache:
                self._state_cache.update(resolved)
        except Exception as exc:
            return ToolResult(output=f"Error writing file: {exc}", is_error=True)

        return ToolResult(output=f"Successfully edited {params.file_path}")
