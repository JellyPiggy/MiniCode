from __future__ import annotations

import asyncio
from pathlib import Path

from mini_code.cache import FileCache
from mini_code.tools import ToolRegistry, create_default_registry
from mini_code.tools.edit_file import EditFile, Params as EditFileParams
from mini_code.tools.file_state_cache import FileStateCache
from mini_code.tools.read_file import Params as ReadFileParams
from mini_code.tools.read_file import ReadFile
from mini_code.tools.write_file import Params as WriteFileParams
from mini_code.tools.write_file import WriteFile


def test_tool_registry_registers_and_disables_tools() -> None:
    registry = ToolRegistry()
    tool = ReadFile()

    registry.register(tool)
    registry.disable("ReadFile")

    assert registry.get("ReadFile") is tool
    assert registry.is_enabled("ReadFile") is False
    registry.enable("ReadFile")
    assert registry.is_enabled("ReadFile") is True


def test_tool_schema_has_name_description_and_input_schema() -> None:
    schema = ReadFile().get_schema()

    assert schema["name"] == "ReadFile"
    assert "description" in schema
    assert schema["input_schema"]["type"] == "object"


def test_registry_formats_openai_schemas() -> None:
    registry = ToolRegistry()
    registry.register(ReadFile())

    schema = registry.get_all_schemas(protocol="openai")[0]

    assert schema["type"] == "function"
    assert schema["name"] == "ReadFile"
    assert "parameters" in schema


def test_create_default_registry_contains_basic_file_tools() -> None:
    registry = create_default_registry()

    assert registry.get("ReadFile") is not None
    assert registry.get("WriteFile") is not None
    assert registry.get("EditFile") is not None
    assert registry.get("Task") is not None
    assert registry.get("TeamCreate") is not None
    assert registry.get("SendMessage") is not None


def test_read_file_outputs_numbered_lines(tmp_path: Path) -> None:
    path = tmp_path / "sample.txt"
    path.write_text("one\ntwo\nthree\n", encoding="utf-8")

    result = asyncio.run(
        ReadFile().execute(ReadFileParams(file_path=str(path), offset=1, limit=1))
    )

    assert result.is_error is False
    assert result.output == "2\ttwo"


def test_read_file_records_cache_and_state(tmp_path: Path) -> None:
    path = tmp_path / "sample.txt"
    path.write_text("one", encoding="utf-8")
    file_cache = FileCache()
    state_cache = FileStateCache()

    result = asyncio.run(
        ReadFile(file_cache, state_cache).execute(ReadFileParams(file_path=str(path)))
    )

    assert result.output == "1\tone"
    assert len(file_cache) == 1
    assert state_cache.check(str(path.resolve())) == (True, "")


def test_write_file_creates_new_file(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "sample.txt"

    result = asyncio.run(
        WriteFile().execute(WriteFileParams(file_path=str(path), content="hello"))
    )

    assert result.is_error is False
    assert path.read_text(encoding="utf-8") == "hello"


def test_write_existing_file_requires_prior_read(tmp_path: Path) -> None:
    path = tmp_path / "sample.txt"
    path.write_text("old", encoding="utf-8")
    state_cache = FileStateCache()

    result = asyncio.run(
        WriteFile(file_state_cache=state_cache).execute(
            WriteFileParams(file_path=str(path), content="new")
        )
    )

    assert result.is_error is True
    assert "not been read" in result.output


def test_edit_file_replaces_unique_string_after_read(tmp_path: Path) -> None:
    path = tmp_path / "sample.txt"
    path.write_text("hello world", encoding="utf-8")
    state_cache = FileStateCache()
    asyncio.run(ReadFile(file_state_cache=state_cache).execute(ReadFileParams(file_path=str(path))))

    result = asyncio.run(
        EditFile(file_state_cache=state_cache).execute(
            EditFileParams(
                file_path=str(path),
                old_string="world",
                new_string="Mini Code",
            )
        )
    )

    assert result.is_error is False
    assert path.read_text(encoding="utf-8") == "hello Mini Code"


def test_edit_file_rejects_duplicate_old_string(tmp_path: Path) -> None:
    path = tmp_path / "sample.txt"
    path.write_text("x x", encoding="utf-8")

    result = asyncio.run(
        EditFile().execute(
            EditFileParams(file_path=str(path), old_string="x", new_string="y")
        )
    )

    assert result.is_error is True
    assert "must be unique" in result.output
