from __future__ import annotations

from pathlib import Path

import pytest

from mini_code.config import ProviderConfig, build_child_env, load_config, resolve_env_vars
from mini_code.validator import (
    ConfigError,
    lookup_model_context_window,
    validate_config_structure,
    validate_providers,
)


def test_load_config_with_defaults(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
providers:
  - name: main
    protocol: anthropic
    base_url: https://api.anthropic.com
    model: claude-sonnet-4-6
""",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.permission_mode == "default"
    assert len(config.providers) == 1
    assert config.providers[0].name == "main"
    assert config.providers[0].context_window == 0
    assert config.providers[0].get_context_window() == 200_000
    assert config.mcp_servers == []
    assert config.worktree.symlink_directories == ["node_modules", ".venv", "vendor"]


def test_load_config_with_all_sections(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(
        """
providers:
  - name: main
    protocol: openai-compat
    base_url: https://example.test/v1
    model: gpt-4o
    api_key: ${MINI_CODE_TEST_KEY}
    thinking: false
    context_window: 123456
    max_output_tokens: 4096
permission_mode: acceptEdits
mcp_servers:
  - name: docs
    command: python
    args: ["server.py"]
    env:
      TOKEN: ${MINI_CODE_TEST_KEY}
hooks:
  - event: stop
    actions: []
enable_fork: true
enable_verification_agent: true
worktree:
  symlink_directories: ["node_modules"]
  stale_cleanup_interval: 120
  stale_cutoff_hours: 12
teammate_mode: in-process
enable_coordinator_mode: true
""",
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.permission_mode == "acceptEdits"
    assert config.providers[0].get_context_window() == 123456
    assert config.providers[0].get_max_output_tokens() == 4096
    assert config.mcp_servers[0].is_stdio is True
    assert config.raw_hooks == [{"event": "stop", "actions": []}]
    assert config.enable_fork is True
    assert config.enable_verification_agent is True
    assert config.worktree.stale_cleanup_interval == 120
    assert config.teammate_mode == "in-process"
    assert config.enable_coordinator_mode is True


def test_env_var_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINI_CODE_TEST_KEY", "secret")

    assert resolve_env_vars("token=${MINI_CODE_TEST_KEY}") == "token=secret"
    assert resolve_env_vars("${MISSING_VALUE}") == "${MISSING_VALUE}"
    assert build_child_env({"TOKEN": "${MINI_CODE_TEST_KEY}"})["TOKEN"] == "secret"


def test_provider_uses_protocol_api_key_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-key")
    provider = ProviderConfig(
        name="main",
        protocol="anthropic",
        base_url="https://api.anthropic.com",
        model="claude-sonnet-4-6",
    )

    assert provider.resolve_api_key() == "anthropic-key"


@pytest.mark.parametrize(
    "model, expected",
    [
        ("claude-sonnet-4-6-1m", 1_000_000),
        ("gpt-4.1-mini", 1_000_000),
        ("gpt-4o", 128_000),
        ("gpt-4-turbo", 128_000),
        ("o3-mini", 200_000),
        ("gpt-3.5-turbo", 16_385),
        ("unknown-model", 0),
    ],
)
def test_model_context_window_lookup(model: str, expected: int) -> None:
    assert lookup_model_context_window(model) == expected


def test_validate_config_rejects_missing_providers() -> None:
    with pytest.raises(ConfigError, match="providers"):
        validate_config_structure({})


def test_validate_provider_rejects_invalid_protocol() -> None:
    with pytest.raises(ConfigError, match="invalid protocol"):
        validate_providers(
            [
                {
                    "name": "main",
                    "protocol": "bad",
                    "base_url": "https://example.test",
                    "model": "model",
                }
            ]
        )


@pytest.mark.parametrize("bad", [-1, True, "1000", 3.14])
def test_validate_provider_rejects_bad_context_window(bad: object) -> None:
    with pytest.raises(ConfigError, match="context_window"):
        validate_providers(
            [
                {
                    "name": "main",
                    "protocol": "anthropic",
                    "base_url": "https://example.test",
                    "model": "claude-sonnet-4-6",
                    "context_window": bad,
                }
            ]
        )


def test_validate_mcp_server_requires_command_or_url() -> None:
    with pytest.raises(ConfigError, match="must have either"):
        validate_config_structure(
            {
                "providers": [
                    {
                        "name": "main",
                        "protocol": "anthropic",
                        "base_url": "https://example.test",
                        "model": "claude-sonnet-4-6",
                    }
                ],
                "mcp_servers": [{"name": "docs"}],
            }
        )
