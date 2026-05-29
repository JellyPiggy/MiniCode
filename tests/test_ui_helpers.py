from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

HAS_TEXTUAL = importlib.util.find_spec("textual") is not None

if HAS_TEXTUAL:
    from mini_code.app import scan_files_for_at


@pytest.mark.skipif(not HAS_TEXTUAL, reason="Textual is not installed")
def test_scan_files_for_at_returns_matching_files(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("hi", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "ignored").write_text("x", encoding="utf-8")

    matches = scan_files_for_at("READ", str(tmp_path))

    assert matches == ["README.md"]


def test_interactive_cli_reports_missing_config_before_textual_start() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "mini_code"],
        cwd=str(Path.cwd()),
        text=True,
        capture_output=True,
    )

    assert result.returncode == 1
    assert "No config file found" in result.stderr


@pytest.mark.skipif(HAS_TEXTUAL, reason="Only checks the missing-Textual fallback")
def test_interactive_cli_reports_missing_textual_after_config(tmp_path: Path) -> None:
    config_dir = tmp_path / ".mini_code"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        """
providers:
  - name: main
    protocol: anthropic
    base_url: https://example.test
    model: claude-sonnet-4-6
    api_key: test-key
""",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path.cwd())

    result = subprocess.run(
        [sys.executable, "-m", "mini_code"],
        cwd=str(tmp_path),
        env=env,
        text=True,
        capture_output=True,
    )

    assert result.returncode == 1
    assert "Textual is required" in result.stderr


def test_textual_dependency_declared() -> None:
    pyproject = Path("pyproject.toml").read_text(encoding="utf-8")

    assert "textual" in pyproject
    assert importlib.util.find_spec("mini_code.app") is not None
