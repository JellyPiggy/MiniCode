from __future__ import annotations

from pathlib import Path

from mini_code.instructions import load_instructions, process_includes


def test_load_instructions_reads_project_file(tmp_path: Path) -> None:
    (tmp_path / "MINI_CODE.md").write_text("project rules", encoding="utf-8")

    assert load_instructions(str(tmp_path)) == "project rules"


def test_load_instructions_reads_project_directory_file(tmp_path: Path) -> None:
    config_dir = tmp_path / ".mini_code"
    config_dir.mkdir()
    (config_dir / "MINI_CODE.md").write_text("local rules", encoding="utf-8")

    assert load_instructions(str(tmp_path)) == "local rules"


def test_process_includes_expands_files_inside_project(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "rules.md").write_text("included rules", encoding="utf-8")

    content = process_includes("@include docs/rules.md", tmp_path, tmp_path)

    assert content == "included rules"


def test_process_includes_blocks_files_outside_project(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-mini-code.md"
    outside.write_text("secret", encoding="utf-8")

    content = process_includes(f"@include ../{outside.name}", tmp_path, tmp_path)

    assert "blocked" in content


def test_process_includes_reports_missing_file(tmp_path: Path) -> None:
    content = process_includes("@include missing.md", tmp_path, tmp_path)

    assert "file not found" in content
