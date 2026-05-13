from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from mini_code.validator import (
    DEFAULT_CONTEXT_WINDOW,
    ConfigError,
    lookup_model_context_window,
    validate_config_structure,
)

_ENV_KEY_MAP = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "openai-compat": "OPENAI_API_KEY",
}

_ENV_VAR_RE = re.compile(r"\$\{([^}]+)\}")


@dataclass
class ProviderConfig:
    name: str
    protocol: str
    base_url: str
    model: str
    api_key: str = ""
    thinking: bool = False
    context_window: int = 0
    max_output_tokens: int = 0
    _fetched_context_window: int = field(default=0, repr=False)

    def resolve_api_key(self) -> str:
        if self.api_key:
            return resolve_env_vars(self.api_key)
        env_var = _ENV_KEY_MAP.get(self.protocol, "")
        return os.environ.get(env_var, "")

    def set_fetched_context_window(self, window: int) -> None:
        if window > 0:
            self._fetched_context_window = window

    def get_context_window(self) -> int:
        if self.context_window > 0:
            return self.context_window
        if self._fetched_context_window > 0:
            return self._fetched_context_window
        window = lookup_model_context_window(self.model)
        if window > 0:
            return window
        if "claude" in self.model.lower():
            return DEFAULT_CONTEXT_WINDOW
        return 128_000

    def get_max_output_tokens(self) -> int:
        if self.max_output_tokens > 0:
            return self.max_output_tokens
        if self.thinking:
            return 64_000
        return 8192


def resolve_env_vars(value: str) -> str:
    return _ENV_VAR_RE.sub(lambda match: os.environ.get(match.group(1), match.group(0)), value)


def build_child_env(declared_env: dict[str, str] | None) -> dict[str, str]:
    env: dict[str, str] = {}
    path = os.environ.get("PATH", "")
    if path:
        env["PATH"] = path
    for key, value in (declared_env or {}).items():
        env[key] = resolve_env_vars(value)
    return env


@dataclass
class MCPServerConfig:
    name: str
    command: str | None = None
    args: list[str] = field(default_factory=list)
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)

    @property
    def is_stdio(self) -> bool:
        return self.command is not None


@dataclass
class WorktreeConfig:
    symlink_directories: list[str] = field(
        default_factory=lambda: ["node_modules", ".venv", "vendor"]
    )
    stale_cleanup_interval: int = 3600
    stale_cutoff_hours: int = 24


@dataclass
class AppConfig:
    providers: list[ProviderConfig]
    permission_mode: str = "default"
    mcp_servers: list[MCPServerConfig] = field(default_factory=list)
    raw_hooks: list[dict] = field(default_factory=list)
    enable_fork: bool = False
    enable_verification_agent: bool = False
    worktree: WorktreeConfig = field(default_factory=WorktreeConfig)
    teammate_mode: str = ""
    enable_coordinator_mode: bool = False


def _load_single_file(path: Path) -> AppConfig:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Failed to parse config {path}: {exc}") from exc

    validated = validate_config_structure(raw)

    providers = [
        ProviderConfig(
            name=provider["name"],
            protocol=provider["protocol"],
            base_url=provider["base_url"],
            model=provider["model"],
            api_key=provider["api_key"],
            thinking=provider["thinking"],
            context_window=provider["context_window"],
            max_output_tokens=provider["max_output_tokens"],
        )
        for provider in validated["providers"]
    ]

    mcp_servers = [
        MCPServerConfig(
            name=server["name"],
            command=server["command"],
            args=server["args"],
            url=server["url"],
            headers=server["headers"],
            env=server["env"],
        )
        for server in validated["mcp_servers"]
    ]

    worktree = validated["worktree"]
    worktree_config = WorktreeConfig(
        symlink_directories=worktree["symlink_directories"],
        stale_cleanup_interval=worktree["stale_cleanup_interval"],
        stale_cutoff_hours=worktree["stale_cutoff_hours"],
    )

    return AppConfig(
        providers=providers,
        permission_mode=validated["permission_mode"],
        mcp_servers=mcp_servers,
        raw_hooks=validated["hooks"],
        enable_fork=validated["enable_fork"],
        enable_verification_agent=validated["enable_verification_agent"],
        worktree=worktree_config,
        teammate_mode=validated["teammate_mode"],
        enable_coordinator_mode=validated["enable_coordinator_mode"],
    )


def _merge_config(base: AppConfig, override: AppConfig) -> AppConfig:
    if override.providers:
        base.providers = override.providers
    if override.permission_mode != "default":
        base.permission_mode = override.permission_mode

    if override.mcp_servers:
        by_name = {server.name: index for index, server in enumerate(base.mcp_servers)}
        for server in override.mcp_servers:
            if server.name in by_name:
                base.mcp_servers[by_name[server.name]] = server
            else:
                by_name[server.name] = len(base.mcp_servers)
                base.mcp_servers.append(server)

    base.raw_hooks.extend(override.raw_hooks)
    if override.enable_fork:
        base.enable_fork = True
    if override.enable_verification_agent:
        base.enable_verification_agent = True
    if override.teammate_mode:
        base.teammate_mode = override.teammate_mode
    if override.enable_coordinator_mode:
        base.enable_coordinator_mode = True
    return base


def load_config(path: Path | None = None) -> AppConfig:
    if path is not None:
        if not path.exists():
            raise ConfigError(f"Config file not found: {path}")
        return _load_single_file(path)

    cwd = Path.cwd()
    home = Path.home()
    candidates = [
        home / ".mini_code" / "config.yaml",
        cwd / ".mini_code" / "config.yaml",
        cwd / ".mini_code" / "config.local.yaml",
    ]

    merged: AppConfig | None = None
    for candidate in candidates:
        if not candidate.exists():
            continue
        layer = _load_single_file(candidate)
        merged = layer if merged is None else _merge_config(merged, layer)

    if merged is None:
        raise ConfigError(
            "No config file found. Expected .mini_code/config.yaml "
            "in project or ~/.mini_code/config.yaml"
        )

    return merged
